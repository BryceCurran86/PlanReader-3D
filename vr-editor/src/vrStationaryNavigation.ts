/** Local WebXR viewer navigation. No edits to scene geometry or measurement evidence. */
export type Xz=[number,number];
export type StickSource={handedness?:string;targetRayMode?:string;gamepad?:{mapping?:string;axes?:readonly number[];buttons?:readonly ({pressed?:boolean}|null)[]}|null};
export type NavigationWall={start:Xz;end:Xz;halfThickness?:number};
/** A plan guide has no physical height and must never obstruct locomotion. */
export function navigationWallFace(geometry:{kind:string;heightM?:number}|null|undefined,visible:boolean):boolean{
 return visible&&geometry?.kind==="wallFace"&&typeof geometry.heightM==="number"&&Number.isFinite(geometry.heightM)&&geometry.heightM>0;
}
export function standardThumbstick(source:StickSource|null|undefined):Xz{
 const a=source?.gamepad?.axes;
 // XR standard thumbstick axes are 2/3, never guess unknown mappings.
 if(source?.targetRayMode!=="tracked-pointer"||source.gamepad?.mapping!=="xr-standard"||!a||a.length<4)return [0,0];
 const x=a[2],y=a[3];
 if(![x,y].every(n=>Number.isFinite(n)&&Math.abs(n)<=1))return [0,0];
 const magnitude=Math.hypot(x,y);
 if(magnitude<=.2)return [0,0];
 const scale=Math.min(1,(magnitude-.2)/.8)/magnitude;
 return [x*scale,y*scale];
}
export function walkDelta(stick:Xz,forward:Xz,speed:number,dt:number):Xz{
 const n=Math.hypot(...forward);
 if(n<.01||![...stick,...forward,speed,dt].every(Number.isFinite)||speed<0||dt<=0)return [0,0];
 const [fx,fz]=forward.map(v=>v/n);
 const d=Math.min(dt,.05)*Math.min(speed,3);
 return [(stick[0]*-fz-stick[1]*fx)*d,(stick[0]*fx-stick[1]*fz)*d];
}
function segmentDistance(p:Xz,w:NavigationWall){
 const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],l=dx*dx+dz*dz;
 const t=l>0?Math.min(1,Math.max(0,((p[0]-w.start[0])*dx+(p[1]-w.start[1])*dz)/l)):0;
 return Math.hypot(p[0]-w.start[0]-t*dx,p[1]-w.start[1]-t*dz);
}
export function collisionLimitedStep(from:Xz,delta:Xz,walls:readonly NavigationWall[],radius=.25):Xz{
 if(![...from,...delta,radius].every(Number.isFinite)||radius<=0)return [0,0];
 const steps=Math.max(1,Math.ceil(Math.hypot(...delta)/.05));
 // Broad-phase: skip distant walls before checking each movement substep.
 const minX=Math.min(from[0],from[0]+delta[0]),maxX=Math.max(from[0],from[0]+delta[0]);
 const minZ=Math.min(from[1],from[1]+delta[1]),maxZ=Math.max(from[1],from[1]+delta[1]);
 const nearby=walls.filter(w=>{const pad=radius+Math.max(0,w.halfThickness??0);return Math.max(w.start[0],w.end[0])+pad>=minX&&Math.min(w.start[0],w.end[0])-pad<=maxX&&Math.max(w.start[1],w.end[1])+pad>=minZ&&Math.min(w.start[1],w.end[1])-pad<=maxZ;});
 if(steps>100)return [0,0];
 let p:Xz=[...from];
 const clear=(q:Xz)=>nearby.every(w=>{
  const old=segmentDistance(p,w),next=segmentDistance(q,w);
  return next>=radius+Math.max(0,w.halfThickness??0)||next>old+1e-7;
 });
 for(let i=0;i<steps;i++){
  const x=delta[0]/steps,z=delta[1]/steps;
  const full:Xz=[p[0]+x,p[1]+z];
  if(clear(full)){p=full;continue;}
  const slideX:Xz=[p[0]+x,p[1]];
  if(clear(slideX))p=slideX;
  const slideZ:Xz=[p[0],p[1]+z];
  if(clear(slideZ))p=slideZ;
 }
 return [p[0]-from[0],p[1]-from[1]];
}
export function snapTurn(axis:number,armed:boolean){
 if(!Number.isFinite(axis)||Math.abs(axis)<.25)return {angle:0,armed:true};
 if(!armed||Math.abs(axis)<.7)return {angle:0,armed};
 return {angle:Math.sign(axis)*Math.PI/6,armed:false};
}
/** Offset reference-space origin, rotating around current head, not model origin. */
export function navigationOffset(head:{x:number;y:number;z:number},delta:{x:number;y:number;z:number},yaw:number){
 const c=Math.cos(yaw),s=Math.sin(yaw);
 const x=head.x+delta.x,z=head.z+delta.z;
 return {position:{x:head.x-(c*x+s*z),y:-delta.y,z:head.z-(-s*x+c*z)},orientation:{x:0,y:Math.sin(yaw/2),z:0,w:Math.cos(yaw/2)}};
}

/** Compose rigid yaw transforms in a single stable base reference space. */
export type NavOffset=ReturnType<typeof navigationOffset>;
export const identityNavOffset=():NavOffset=>({position:{x:0,y:0,z:0},orientation:{x:0,y:0,z:0,w:1}});
export function composeNavigationOffset(a:NavOffset,b:NavOffset):NavOffset{
 const {y,w}=a.orientation,c=w*w-y*y,s=2*y*w;
 const ay=y*b.orientation.w+w*b.orientation.y,aw=w*b.orientation.w-y*b.orientation.y;
 const n=Math.hypot(ay,aw)||1;
 return {position:{x:a.position.x+c*b.position.x+s*b.position.z,y:a.position.y+b.position.y,z:a.position.z-s*b.position.x+c*b.position.z},orientation:{x:0,y:ay/n,z:0,w:aw/n}};
}

/**
 * Vertical flight on the right stick's forward/back axis: hover anywhere between the walking floor of the displayed
 * level (the datum, lift 0) and roof-inspection height. Heights are measured from that level's floor.
 */
export const FLIGHT_SPEED_M_S=1.5;
/** Flight follows the user's walk-speed choice (slow/normal/fast). */
export function flightSpeed(walkSpeed:number){return Number.isFinite(walkSpeed)&&walkSpeed>0?Math.max(.5,Math.min(4,walkSpeed*1.25)):FLIGHT_SPEED_M_S;}
/** xr-standard thumbstick press (button 3) on a tracked controller; unknown mappings are never guessed. */
export function thumbstickPressed(source:StickSource|null|undefined):boolean{
 return source?.targetRayMode==="tracked-pointer"&&source.gamepad?.mapping==="xr-standard"&&source.gamepad.buttons?.[3]?.pressed===true;
}
export const ROOF_INSPECTION_CLEARANCE_M=8;
export const WALL_TOP_CLEARANCE_M=.3;
/** Vertical input in [-1,1] (positive rises) only when the stick is clearly pushed forward/back, so it never fights snap turn. */
export function flightInput(stick:Xz):number{
 const [x,y]=stick;
 if(![x,y].every(Number.isFinite)||Math.abs(y)<.35||Math.abs(y)<Math.abs(x)*1.5)return 0;
 return Math.max(-1,Math.min(1,-y));
}
/** Snap turn only reads the stick when it is mostly sideways. */
export function turnAxis(stick:Xz):number{return Number.isFinite(stick[0])&&Math.abs(stick[0])>=Math.abs(stick[1])?stick[0]:0;}
/**
 * Height change for one frame. `lift` is the current height above walking level; flight never goes below it,
 * and never above the highest wall top plus the roof-inspection clearance. Releasing the stick hovers in place.
 */
export function verticalFlightStep(input:number,lift:number,wallTopM:number,speed=FLIGHT_SPEED_M_S,dt=0,minLift=0):number{
 if(![input,lift,wallTopM,speed,dt,minLift].every(Number.isFinite)||!input||speed<=0||dt<=0)return 0;
 const maxLift=Math.max(2.4,wallTopM)+ROOF_INSPECTION_CLEARANCE_M;
 const floor=Math.max(0,Math.min(minLift,lift));
 // Already higher (e.g. bird's-eye): never pull the viewer down unless they descend.
 const next=Math.max(floor,Math.min(Math.max(maxLift,lift),lift+input*Math.min(speed,4)*Math.min(dt,.05)));
 return next-lift;
}
/** Walls only block a hovering viewer whose head is still below their tops. */
export function hoverClearsWalls(headY:number,wallTopM:number){return Number.isFinite(headY)&&Number.isFinite(wallTopM)&&headY>wallTopM+WALL_TOP_CLEARANCE_M;}
/**
 * Descent collision: hovering above the building, descent stops once the head is just clear of the wall tops,
 * so the viewer cannot sink through the roof. Away from the building (or already inside it) the floor is the limit.
 */
export function descentFloorLift(lift:number,headY:number,wallTopM:number,overBuilding:boolean):number{
 // Holding at the stop height (head exactly at the clearance) must keep holding, so the comparison is inclusive.
 if(![lift,headY,wallTopM].every(Number.isFinite)||!overBuilding||headY<wallTopM+WALL_TOP_CLEARANCE_M-1e-6)return 0;
 return Math.max(0,lift-(headY-(wallTopM+WALL_TOP_CLEARANCE_M)));
}
/** Offset that returns the viewer to the walking floor in one step, keeping plan position and heading. */
export function groundReturnDelta(lift:number):number{return Number.isFinite(lift)&&lift>0?-lift:0;}

/** Include actual roof, fascia and upper geometry, not just wall height. */
export function inspectionTop(wallTop:number,vertices:readonly (readonly number[])[]):number{
 let top=Number.isFinite(wallTop)?Math.max(0,wallTop):0;
 for(const v of vertices)if(v.length===3&&v.every(Number.isFinite))top=Math.max(top,v[1]);
 return top;
}
/** Allow inspection of the entire displayed site, without shrinking the original walk area. */
export function inspectionBounds(building:{minX:number;maxX:number;minZ:number;maxZ:number},site:{minX:number;maxX:number;minZ:number;maxZ:number}|null){
 const s=site&&[site.minX,site.maxX,site.minZ,site.maxZ].every(Number.isFinite)?site:building;
 return {minX:Math.min(building.minX-3,s.minX-1),maxX:Math.max(building.maxX+3,s.maxX+1),minZ:Math.min(building.minZ-3,s.minZ-1),maxZ:Math.max(building.maxZ+3,s.maxZ+1)};
}
