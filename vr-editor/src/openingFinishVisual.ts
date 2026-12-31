import {createArchitecturalGlass} from "./architecturalGlazing.ts";
import * as THREE from "three";
import {openingFinishLayout,coveringFor,fullArchitrave,profileSection} from "./openingFinishGeometry.ts";
import type {FinishPart} from "./openingFinishGeometry.ts";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {freezeStaticMesh,getPooledMaterial,sharedUnitBox,sharedUnitRoundedBox} from "./renderPerformancePool.ts";
function finishMaterial(o:WallAdditionOpening,part:FinishPart,color:number){
 const m=coveringFor(o,part);
 return getPooledMaterial(`opening-finish:${m}:${color}`,()=>new THREE.MeshPhysicalMaterial({
  color,
  roughness:m==="clear-timber"?.34:m==="brushed-metal"?.28:m==="powder-coated-aluminium"?.32:.38,
  metalness:m==="brushed-metal"?.88:m==="powder-coated-aluminium"?.48:.02,
  clearcoat:m==="clear-timber"?.42:m==="painted-timber"?.20:.12,
  clearcoatRoughness:.28,
  envMapIntensity:m==="powder-coated-aluminium"||m==="brushed-metal"?1.35:1.1,
 }));
}
let doorTexturesCache:Record<"garage"|"panel",{normalMap:THREE.DataTexture;roughnessMap:THREE.DataTexture}>|null=null;
function doorPanelTextures(kind:"garage"|"panel"){
 if(!doorTexturesCache){
  const make=(isGarage:boolean)=>{
   const size=256,nrm=new Uint8Array(size*size*4),rgh=new Uint8Array(size*size*4),h=new Float32Array(size*size);
   for(let y=0;y<size;y++)for(let x=0;x<size;x++){
    const u=x/size,v=y/size,grain=(((Math.imul(x+17,73856093)^Math.imul(y+31,19349663))>>>0)%11-5)*0.008;
    let elev=0.85,rough=isGarage?0.36:0.38;
    if(isGarage){
     // 4 horizontal Colorbond sectional panels + crisp bevel grooves & fine micro-ribs
     const p=(v*4)%1,rib=(v*24)%1;
     const seam=p<0.025||p>0.975,bevel=p<0.06||p>0.94;
     const microRib=rib<0.07?0.06:0;
     elev=seam?0.08:bevel?0.50:0.88-microRib;
     rough=seam?0.88:bevel?0.52:0.34+microRib*2.2+grain;
    }else{
     // Contemporary architectural recessed horizontal router lines (4 clean grooves)
     const margin=u>0.06&&u<0.94;
     const groove=margin&&[0.2,0.4,0.6,0.8].some(g=>Math.abs(v-g)<0.008);
     const edgeBevel=u<0.018||u>0.982||v<0.012||v>0.988;
     elev=groove?0.20:edgeBevel?0.55:0.86;
     rough=groove?0.74:edgeBevel?0.48:0.36+grain;
    }
    h[y*size+x]=elev;
    const i=(y*size+x)*4,rv=Math.max(20,Math.min(250,Math.round(rough*255)));
    rgh[i]=rgh[i+1]=rgh[i+2]=rv;rgh[i+3]=255;
   }
   const at=(x:number,y:number)=>h[Math.max(0,Math.min(size-1,y))*size+Math.max(0,Math.min(size-1,x))];
   for(let y=0;y<size;y++)for(let x=0;x<size;x++){
    const dx=(at(x-1,y)-at(x+1,y))*2.8,dy=(at(x,y-1)-at(x,y+1))*2.8,len=Math.hypot(dx,dy,1),i=(y*size+x)*4;
    nrm[i]=Math.round(127.5*(1+dx/len));nrm[i+1]=Math.round(127.5*(1+dy/len));nrm[i+2]=Math.round(127.5*(1+1/len));nrm[i+3]=255;
   }
   const normalMap=new THREE.DataTexture(nrm,size,size,THREE.RGBAFormat);normalMap.colorSpace=THREE.NoColorSpace;normalMap.anisotropy=4;normalMap.userData.sharedTexture=true;normalMap.needsUpdate=true;
   const roughnessMap=new THREE.DataTexture(rgh,size,size,THREE.RGBAFormat);roughnessMap.colorSpace=THREE.NoColorSpace;roughnessMap.anisotropy=4;roughnessMap.userData.sharedTexture=true;roughnessMap.needsUpdate=true;
   return {normalMap,roughnessMap};
  };
  doorTexturesCache={garage:make(true),panel:make(false)};
 }
 return doorTexturesCache[kind];
}
function mitredArchitrave(wall:WallVisual,o:WallAdditionOpening,side:"left"|"right"){
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l,sign=side==="left"?1:-1;
 const a=.045,d=.016,w=o.widthM,h=o.heightM,window=o.openingKind==="window",z=wallAssembly(wall.assembly).thicknessMm/2000+.001;
 const shape=new THREE.Shape();shape.moveTo(0,0);shape.lineTo(a,0);for(const [x,y] of [...profileSection].reverse())shape.lineTo(x*a,y*d);shape.closePath();
 const parts:THREE.BufferGeometry[]=[];
 function run(x:number,y:number,ax:number,ay:number,cx:number,cy:number,len:number,mitreStart:boolean,mitreEnd:boolean){
  const g=new THREE.ExtrudeGeometry(shape,{depth:len,bevelEnabled:false});const p=g.getAttribute("position");
  for(let i=0;i<p.count;i++){const u=p.getX(i),v=p.getY(i),t=p.getZ(i),start=mitreStart?-u:0,end=len+(mitreEnd?u:0),along=start+t/len*(end-start);const X=x+ax*along+cx*u,Y=y+ay*along+cy*u;p.setXYZ(i,wall.start[0]+dx*(o.offsetM+X)-dz*sign*(z+v),o.sillHeightM+Y,wall.start[1]+dz*(o.offsetM+X)+dx*sign*(z+v));}
  p.needsUpdate=true;g.computeVertexNormals();parts.push(g);
 }
 run(0,0,0,1,-1,0,h,window,true);run(w,0,0,1,1,0,h,window,true);run(0,h,1,0,0,1,w,true,true);if(window)run(0,0,1,0,0,-1,w,true,true);
 const g=mergeGeometries(parts,false);parts.forEach(p=>p.dispose());if(!g)return null;
 const part=`architrave-${side}` as const,mesh=new THREE.Mesh(g,finishMaterial(o,part,o.trimColors?.[part]??o.frameColor??0xe8e6df));mesh.name=part;mesh.userData.openingComponent={openingId:o.openingId,part};mesh.userData.nominalOpeningFrame=true;mesh.castShadow=true;mesh.receiveShadow=true;return mesh;
}
import {RoundedBoxGeometry} from "three/addons/geometries/RoundedBoxGeometry.js";
import type {WallVisual} from "./buildPlacement.ts";
import {openingFits,planLength} from "./buildPlacement.ts";
import type {WallAdditionOpening} from "./wallAdditionProtocol.ts";
import {wallAssembly,isExteriorBoundaryWall} from "./wallProfiles.ts";
/** Presentation-only frame within the existing aperture. No change to
 * clearances, source geometry, walkability or construction certification. */
export function openingFrameVisual(wall:WallVisual,o:WallAdditionOpening):THREE.InstancedMesh|null{
 if(!openingFits(wall,o)||o.openingKind==="passage")return null;
 const l=planLength(wall.start,wall.end),w=o.widthM,h=o.heightM;
 if(l<.05||w<.25||h<.25)return null;
 const t=Math.min(o.openingKind==="window"?.045:.035,w/8,h/8);
 // Span the nominal assembly, including thick external masonry, rather than leaving a floating jamb.
 const depth=wallAssembly(wall.assembly).thicknessMm/1000;
 const boxes=[[t/2,h/2,t,h],[w-t/2,h/2,t,h],[w/2,h-t/2,w-2*t,t]];
 if(o.openingKind==="window")boxes.push([w/2,t/2,w-2*t,t]);
 const dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const frame=new THREE.InstancedMesh(sharedUnitBox(),finishMaterial(o,"frame",o.frameColor??(o.openingKind==="window"?0x32383d:0xf4f2ec)),boxes.length);
 const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 for(const [i,[x,y,sx,sy]] of boxes.entries()){
  obj.position.set(wall.start[0]+dx*(o.offsetM+x),o.sillHeightM+y,wall.start[1]+dz*(o.offsetM+x));
  obj.scale.set(sx,sy,depth);obj.updateMatrix();frame.setMatrixAt(i,obj.matrix);
 }
 frame.instanceMatrix.needsUpdate=true;frame.computeBoundingBox();frame.computeBoundingSphere();
 frame.userData.openingComponent={openingId:o.openingId,part:"frame"};frame.userData.nominalOpeningFrame=true;frame.castShadow=true;frame.receiveShadow=true;return freezeStaticMesh(frame);
}
/** Exterior sliders are glazed joinery; internal sliders are neutral painted
 * leaves unless a finish is explicitly selected. Presentation only. */
export function isGlazedSlider(wall:WallVisual,o:WallAdditionOpening){
 return isExteriorBoundaryWall(wall)&&["sliding","two-panel","stacker","wide-stacker"].includes(o.doorMechanism??"");
}
export function nominalDoorSlab(wall:WallVisual,o:WallAdditionOpening):THREE.Mesh|null{
 if(o.openingKind!=="door"||!openingFits(wall,o)||o.widthM<.25||o.heightM<.25)return null;
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const glazed=isGlazedSlider(wall,o),width=o.doorLeafWidthM??(o.widthM-.014);
 const border=Math.min(.045,width/8,o.heightM/8);
 const isGarage=o.doorMechanism==="garage";
 const isExtEntry=isExteriorBoundaryWall(wall)&&o.doorMechanism==="swing";
 const dTex=!glazed?doorPanelTextures(isGarage?"garage":"panel"):null;
 const leafMat=glazed
  ? createArchitecturalGlass(o.glassFinish??"clear")
  : new THREE.MeshPhysicalMaterial({
     color:isGarage?0x444b51:isExtEntry?0x41474c:0xf0efeb,
     normalMap:dTex!.normalMap,roughnessMap:dTex!.roughnessMap,
     normalScale:new THREE.Vector2(isGarage?1.25:.75,isGarage?1.25:.75),
     roughness:1.0,
     metalness:isGarage?.36:.02,
     clearcoat:isGarage?.28:isExtEntry?.34:.22,
     clearcoatRoughness:.30,
     envMapIntensity:isGarage?1.35:1.15,
    });
 const mesh=new THREE.Mesh(glazed?new THREE.BoxGeometry(width-2*border,o.heightM-2*border,.012):new RoundedBoxGeometry(width,o.heightM-.014,.038,2,.0025),leafMat);
 mesh.userData.glazedSlider=glazed;
 mesh.castShadow=!glazed;mesh.receiveShadow=true;
 mesh.position.set(wall.start[0]+dx*(o.offsetM+o.widthM/2),o.sillHeightM+o.heightM/2,wall.start[1]+dz*(o.offsetM+o.widthM/2));
 mesh.rotation.y=-Math.atan2(dz,dx);mesh.userData.nominalDoorSlab=true;return mesh;
}

/** Joinery sash follows the moving pane. Geometry is in world coordinates
 * because the draft door animation uses world-space leaf pivots. */
export function glazedSliderSash(wall:WallVisual,o:WallAdditionOpening,track=0){
 if(!isGlazedSlider(wall,o))return null;
 const width=o.doorLeafWidthM??(o.widthM-.014),h=o.heightM,b=Math.min(.045,width/8,h/8);
 const l=planLength(wall.start,wall.end);if(l<.05||width<=2*b||h<=2*b)return null;
 const dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const offset=o.offsetM+(o.widthM-width)/2;
 const parts:THREE.BufferGeometry[]=[];
 for(const [x,y,sx,sy] of [[b/2,h/2,b,h],[width-b/2,h/2,b,h],[width/2,b/2,width-2*b,b],[width/2,h-b/2,width-2*b,b]]){
  const g=new THREE.BoxGeometry(sx,sy,.042).rotateY(-Math.atan2(dz,dx));
  g.translate(wall.start[0]+dx*(offset+x)-dz*track,o.sillHeightM+y,wall.start[1]+dz*(offset+x)+dx*track);
  parts.push(g);
 }
 const geometry=mergeGeometries(parts,false);parts.forEach(g=>g.dispose());if(!geometry)return null;
 const mesh=new THREE.Mesh(geometry,getPooledMaterial(`slider-sash:${o.frameColor??0x343a3f}`,()=>new THREE.MeshStandardMaterial({color:o.frameColor??0x343a3f,roughness:.30,metalness:.55,envMapIntensity:1.35})));
 mesh.name="Glazed slider aluminium sash";mesh.castShadow=true;mesh.receiveShadow=true;mesh.userData.openingComponent={openingId:o.openingId,part:"frame"};return mesh;
}

/** Recessed glazing perimeter, sash rails and sill, using just two instanced
 * draws per window. No extra clear opening or source dimensions are asserted. */
export function windowDetailVisual(wall:WallVisual,o:WallAdditionOpening):THREE.InstancedMesh[]{
 if(o.openingKind!=="window"||!openingFits(wall,o)||o.widthM<.3||o.heightM<.3)return [];
 const l=planLength(wall.start,wall.end),dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const w=o.widthM,h=o.heightM,depth=wallAssembly(wall.assembly).thicknessMm/1000;
 const t=Math.min(.045,w/8,h/8),g=.008;
 type Strip=[number,number,number,number,number,number];
 const seals:Strip[]=[[t+g/2,h/2,g,h-2*t,.014,0],[w-t-g/2,h/2,g,h-2*t,.014,0],[w/2,t+g/2,w-2*t-2*g,g,.014,0],[w/2,h-t-g/2,w-2*t-2*g,g,.014,0]];
 const aluminium:Strip[]=[[w/2,t*.45,w-2*t,t*.35,depth+.018,0],[w/2,h-t*.45,w-2*t,t*.25,depth*.66,0]];
 // Wide openings get a slim centre sash mullion. This is illustrative
 // joinery, not a verified window type or a change to the host aperture.
 if(w>=1.25){aluminium.push([w/2,h/2,.032,h-2*t,.045,0]);}
 // Recessed inner sash beads and twin bottom tracks within the frame.
 for(const z of [-.016,.016]){aluminium.push([w/2,t+.007,w-2*t,.009,.008,z]);}
 const a=wallAssembly(wall.assembly),external=isExteriorBoundaryWall(wall),outside=a.exteriorSide==="left"?1:-1;
 if(external){
  const outer=outside*(depth/2+.018);
  aluminium.push([w/2,.012,w,.018,.045,outer]); // projecting drip sill
  aluminium.push([w/2,h-.008,w,.016,.042,outer]); // head flashing
  aluminium.push([w/2,.005,w-.012,.006,.012,outer+outside*.018]); // drip lip
 }
 const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
 function batch(rows:Strip[],color:number,metalness:number,roughness:number,name:string){
  const mesh=new THREE.InstancedMesh(sharedUnitBox(),getPooledMaterial(`win-detail:${color}:${metalness}:${roughness}`,()=>new THREE.MeshStandardMaterial({color,metalness,roughness})),rows.length);
  rows.forEach(([x,y,sx,sy,sz,offset],i)=>{obj.position.set(wall.start[0]+dx*(o.offsetM+x)-dz*offset,o.sillHeightM+y,wall.start[1]+dz*(o.offsetM+x)+dx*offset);obj.scale.set(sx,sy,sz);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});
  mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();mesh.name=name;mesh.userData.openingComponent={openingId:o.openingId,part:"frame"};mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;mesh.castShadow=metalness>0;return freezeStaticMesh(mesh);
 }
 return [batch(seals,0x1f2325,0,.92,"Window glazing seals"),batch(aluminium,o.frameColor??0x31373c,.58,.30,"Window sash and sill")];
}

/** Independently selectable face finishes. Dimensions are illustrative only. */
export function openingTrimVisual(wall:WallVisual,o:WallAdditionOpening):THREE.Mesh[]{
 if(!openingFits(wall,o)||o.openingKind==="passage")return [];
 const l=planLength(wall.start,wall.end),w=o.widthM,h=o.heightM;
 if(l<.05||w<.25||h<.25)return [];
 const dx=(wall.end[0]-wall.start[0])/l,dz=(wall.end[1]-wall.start[1])/l;
 const result:THREE.Mesh[]=[];
 const layout=openingFinishLayout(wall,o);
 for(const part of ["jamb-left","jamb-right","architrave-left","architrave-right"] as const){
  if(part.startsWith("architrave")&&fullArchitrave(wall,o)){const mesh=mitredArchitrave(wall,o,part.endsWith("left")?"left":"right");if(mesh){result.push(mesh);continue;}}
  const strips=layout.filter(s=>s.part===part);if(!strips.length)continue;
  const mesh=new THREE.InstancedMesh(sharedUnitRoundedBox(),finishMaterial(o,part,o.trimColors?.[part]??o.frameColor??0xe8e6df),strips.length);
  const obj=new THREE.Object3D();obj.rotation.y=-Math.atan2(dz,dx);
  strips.forEach((s,i)=>{const x=(s.x0+s.x1)/2,y=(s.y0+s.y1)/2;obj.position.set(wall.start[0]+dx*(o.offsetM+x)-dz*s.offset,o.sillHeightM+y,wall.start[1]+dz*(o.offsetM+x)+dx*s.offset);obj.scale.set(s.x1-s.x0,s.y1-s.y0,s.depth);obj.updateMatrix();mesh.setMatrixAt(i,obj.matrix);});
  mesh.instanceMatrix.needsUpdate=true;mesh.computeBoundingBox();mesh.computeBoundingSphere();mesh.userData.openingComponent={openingId:o.openingId,part};mesh.userData.nominalOpeningFrame=true;mesh.receiveShadow=true;mesh.castShadow=true;mesh.name=part;result.push(freezeStaticMesh(mesh));
 }
 return result;
}
