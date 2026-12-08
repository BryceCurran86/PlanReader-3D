/** Nominal design finish layout shared by the VR meshes and local takeoff. */
import {openingFits,planLength,wallHeightAt} from "./buildPlacement.ts";
import type {WallVisual} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {wallAssembly} from "./wallProfiles.ts";
export type FinishPart="frame"|"jamb-left"|"jamb-right"|"architrave-left"|"architrave-right";
export type FinishStrip={part:FinishPart;x0:number;x1:number;y0:number;y1:number;depth:number;offset:number;profile:boolean};
export function openingFinishLayout(wall:WallVisual,o:WallAdditionOpening):FinishStrip[]{
 if(!openingFits(wall,o)||o.openingKind==="passage"||o.widthM<.25||o.heightM<.25)return [];
 const w=o.widthM,h=o.heightM,d=wallAssembly(wall.assembly).thicknessMm/1000,t=Math.min(o.openingKind==="window"?.045:.035,w/8,h/8),a=.045,L=planLength(wall.start,wall.end);
 const rows:FinishStrip[]=[];
 const add=(part:FinishPart,x0:number,x1:number,y0:number,y1:number,depth:number,offset:number,profile=false)=>{
  let left=-o.offsetM,right=L-o.offsetM;
  for(const p of wall.openings??[]){if(p.openingId===o.openingId)continue;const lo=p.offsetM-o.offsetM,hi=lo+p.widthM;if(hi<=0)left=Math.max(left,hi/2);else if(lo>=w)right=Math.min(right,(w+lo)/2);else return;}
  x0=Math.max(left,x0);x1=Math.min(right,x1);y0=Math.max(-o.sillHeightM,y0);y1=Math.min(y1,Math.min(wallHeightAt(wall,o.offsetM+x0),wallHeightAt(wall,o.offsetM+x1))-o.sillHeightM);
  if(x1-x0>1e-6&&y1-y0>1e-6)rows.push({part,x0,x1,y0,y1,depth,offset,profile});
 };
 for(const side of ["left","right"] as const){
  const sign=side==="left"?1:-1,j=`jamb-${side}` as const,arch=`architrave-${side}` as const;
  const face=sign*(d/2+.002),archFace=sign*(d/2+.009);
  add(j,0,t,0,h,.004,face);add(j,w-t,w,0,h,.004,face);add(j,t,w-t,h-t,h,.004,face);
  add(arch,-a,0,0,h,.016,archFace,true);add(arch,w,w+a,0,h,.016,archFace,true);add(arch,-a,w+a,h,h+a,.016,archFace,true);
  if(o.openingKind==="window"){add(j,t,w-t,0,t,.004,face);add(arch,-a,w+a,-a,0,.016,archFace,true);}
 }
 return rows;
}
export function openingFinishQuantities(wall:WallVisual,o:WallAdditionOpening){
 const strips=openingFinishLayout(wall,o),d=wallAssembly(wall.assembly).thicknessMm/1000;
 const w=o.widthM,h=o.heightM,t=Math.min(o.openingKind==="window"?.045:.035,w/8,h/8);
 const rows=strips.map(s=>({part:s.part,material:coveringFor(o,s.part),areaM2:(s.x1-s.x0)*(s.y1-s.y0),lengthM:Math.max(s.x1-s.x0,s.y1-s.y0),color:o.trimColors?.[s.part as keyof NonNullable<WallAdditionOpening["trimColors"]>]??o.frameColor??0xe8e6df}));
 const frame=frameSurfaceBreakdown(wall,o);
 const lining=frame.revealM2;
 const cover=rows.filter(r=>r.part.startsWith("architrave")).reduce((n,r)=>n+r.areaM2,0);
 if(fullArchitrave(wall,o))for(const side of ["left","right"] as const){const part=`architrave-${side}` as const;const selected=rows.filter(r=>r.part===part),flat=selected.reduce((n,r)=>n+r.areaM2,0);if(flat>0)selected.forEach(r=>r.areaM2*=architraveSurface(wall,o)/flat);}
 return {openingId:o.openingId,rows,frameLiningM2:lining,frameMaterial:coveringFor(o,"frame"),frameSurface:frame,wallCoverM2:cover,reviewOnly:true as const};
}

export function coveringFor(o:WallAdditionOpening,part:FinishPart){return o.coverings?.[part]??(part==="frame"&&o.openingKind==="window"?"powder-coated-aluminium":"painted-timber");}
// Cross-section runs from inner to outer edge. Back surface is concealed.
export const profileSection=[[0,1],[.35,1],[.55,.78],[.73,.78],[.9,.45],[1,.22]] as const;
export function profiledRunSurface(width:number,depth:number,innerLength:number,outerLength:number,freeEnds:number){
 let area=0;
 for(let i=1;i<profileSection.length;i++){const [a,b]=profileSection[i-1],[c,d]=profileSection[i];area+=Math.hypot((c-a)*width,(d-b)*depth)*(innerLength+(outerLength-innerLength)*(a+c)/2);}
 area+=depth*innerLength+depth*.22*outerLength;
 let cross=0;for(let i=1;i<profileSection.length;i++){const [a,b]=profileSection[i-1],[c,d]=profileSection[i];cross+=(c-a)*width*(b+d)*depth/2;}
 return area+freeEnds*cross;
}
export function fullArchitrave(wall:WallVisual,o:WallAdditionOpening){const a=.045,l=planLength(wall.start,wall.end);return openingFinishLayout(wall,o).length>0&&o.offsetM>=a&&o.offsetM+o.widthM+a<=l&&o.sillHeightM+o.heightM+a<=Math.min(wallHeightAt(wall,o.offsetM-a),wallHeightAt(wall,o.offsetM+o.widthM+a))&&(o.openingKind!=="window"||o.sillHeightM>=a)&&!(wall.openings??[]).some(p=>p!==o&&p.openingId!==o.openingId&&p.offsetM<o.offsetM+o.widthM+2*a&&p.offsetM+p.widthM>o.offsetM-2*a);}
export function architraveSurface(wall:WallVisual,o:WallAdditionOpening){const a=.045,d=.016,w=o.widthM,h=o.heightM,window=o.openingKind==="window";return 2*profiledRunSurface(a,d,h,h+a*(window?2:1),window?0:1)+(window?2:1)*profiledRunSurface(a,d,w,w+2*a,0);}

/** Exact exposed areas of the nominal rectangular frame body. Wall-contact
 * backs and member-to-member contacts are excluded; applied face coverings
 * replace the corresponding frame face, not the reveal. Glazing, stops,
 * tracks and hardware are separate components, not part of this body. */
export function frameSurfaceBreakdown(wall:WallVisual,o:WallAdditionOpening){
 const strips=openingFinishLayout(wall,o);
 if(!strips.length)return {revealM2:0,jambRevealM2:0,headRevealM2:0,sillRevealM2:0,faceM2:0,coveredFaceM2:0,exposedFaceM2:0,freeEndM2:0,exposedBodyM2:0};
 const w=o.widthM,h=o.heightM,d=wallAssembly(wall.assembly).thicknessMm/1000,t=Math.min(o.openingKind==="window"?.045:.035,w/8,h/8),window=o.openingKind==="window";
 const jambRevealM2=2*(h-t*(window?2:1))*d,headRevealM2=(w-2*t)*d,sillRevealM2=window?headRevealM2:0;
 const revealM2=jambRevealM2+headRevealM2+sillRevealM2;
 const faceM2=2*(2*t*h+(w-2*t)*t*(window?2:1));
 const coveredFaceM2=Math.min(faceM2,strips.filter(s=>s.part.startsWith("jamb")).reduce((n,s)=>n+(s.x1-s.x0)*(s.y1-s.y0),0));
 const exposedFaceM2=Math.max(0,faceM2-coveredFaceM2);
 // Ground-contact door bottoms are concealed; raised door ends are exposed.
 const freeEndM2=!window&&o.sillHeightM>1e-6?2*t*d:0;
 return {revealM2,jambRevealM2,headRevealM2,sillRevealM2,faceM2,coveredFaceM2,exposedFaceM2,freeEndM2,exposedBodyM2:revealM2+exposedFaceM2+freeEndM2};
}
