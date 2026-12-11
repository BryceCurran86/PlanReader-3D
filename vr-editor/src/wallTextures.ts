import * as THREE from "three";
import {photoTexture,type ArchitecturalMap} from "./architecturalAssets.ts";
import type {WallProfileId} from "./wallProfiles.ts";
type Pattern="brick"|"block"|"cladding"|"concrete";
export function exteriorPattern(profile:WallProfileId):Pattern|null{
 if(profile.startsWith("brick-veneer")||profile==="double-brick")return "brick";
 if(profile==="blockwork")return "block";
 if(profile.startsWith("external-"))return "cladding";
 if(profile==="concrete")return "concrete";
 return null;
}
export function patternRepeat(pattern:Pattern):[number,number]{
 return pattern==="brick"?[.46,.152]:pattern==="block"?[.8,.4]:pattern==="cladding"?[.5,.18]:[.5,.5];
}
/** Deterministic, low-resolution neutral detail. No external image downloads. */
export function patternPixels(pattern:Pattern,size=128){
 const pixels=new Uint8Array(size*size*4);
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const u=x/size,v=y/size,row=Math.floor(v*2);
  const noise=((Math.imul(x+1,73856093)^Math.imul(y+1,19349663))>>>0)%19;
  const cloud=Math.sin(u*Math.PI*6+Math.sin(v*Math.PI*4))*Math.cos(v*Math.PI*6);
  let shade=230+noise;
  if(pattern==="brick"||pattern==="block"){
   const shifted=(u+(row%2)*.25)%1;
   const mortar=v%0.5<.055||shifted%0.5<.018;
   const localX=shifted%0.5,localY=v%0.5;
   const edge=Math.min(localX,.5-localX,localY,.5-localY);
   shade=mortar?171+noise*.4:218+noise*.65+cloud*6+(Math.floor(shifted*2)===row?8:-4)-Math.max(0,.025-edge)*500;
  }else if(pattern==="cladding"){
   shade=v<.018?151:v<.045?191:232+noise*.35+cloud*3-Math.round(v*12);
  }else shade=222+noise*.6+cloud*8;
  const i=(y*size+x)*4;
  pixels[i]=pixels[i+1]=pixels[i+2]=shade;pixels[i+3]=255;
 }
 // A reserved neutral texel for faces that must remain untextured.
 pixels[0]=pixels[1]=pixels[2]=255;
 return pixels;
}
export function substrateMaps(pattern:Pattern,size=256){
 const relief=new Float32Array(size*size);
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const u=(x+.5)/size,v=(y+.5)/size,n=((Math.imul(x+1,73856093)^Math.imul(y+1,19349663))>>>0)%101/100;
  let h=.62+n*.12+.04*Math.cos(u*Math.PI*6)*Math.cos(v*Math.PI*6);
  if(pattern==="brick"||pattern==="block"){
   const a=((u+(Math.floor(v*2)%2)*.25)%1)%.5,b=v%.5;
   h=.18+.52*Math.min(1,Math.min(a,.5-a,b,.5-b)/.035)+n*.035;
  }else if(pattern==="cladding")h=.22+.6*Math.min(1,v/.045)-.16*v+n*.015;
  relief[y*size+x]=h;
 }
 const normal=new Uint8Array(size*size*4),roughness=new Uint8Array(normal.length);
 const at=(x:number,y:number)=>relief[((y+size)%size)*size+(x+size)%size];
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const dx=(at(x-1,y)-at(x+1,y))*2,dy=(at(x,y-1)-at(x,y+1))*2,l=Math.hypot(dx,dy,1),i=(y*size+x)*4;
  normal.set([Math.round(127.5*(1+dx/l)),Math.round(127.5*(1+dy/l)),Math.round(127.5*(1+1/l)),255],i);
  const r=Math.round(255*(pattern==="cladding"?.65:at(x,y)<.4?.95:.82));
  roughness.set([r,r,r,255],i);
 }
 return {normal,roughness};
}
function linearTexture(bytes:Uint8Array,size:number){
 const t=new THREE.DataTexture(bytes,size,size);t.colorSpace=THREE.NoColorSpace;
 t.wrapS=t.wrapT=THREE.RepeatWrapping;t.magFilter=THREE.LinearFilter;t.minFilter=THREE.LinearMipmapLinearFilter;
 t.generateMipmaps=true;t.anisotropy=4;t.needsUpdate=true;return t;
}
export function createWallTextureLibrary(){
 const cache=new Map<Pattern,THREE.Texture>();
 const reliefCache=new Map<Pattern,{normalMap:THREE.Texture;roughnessMap:THREE.Texture}>();
 return {
  get(profile:WallProfileId){
   const pattern=exteriorPattern(profile);if(!pattern)return null;
   let texture=cache.get(pattern);
   if(!texture){
    texture=photoTexture((pattern+"-colour.jpg") as ArchitecturalMap)??new THREE.DataTexture(patternPixels(pattern,256),256,256,THREE.RGBAFormat);
    texture.colorSpace=THREE.SRGBColorSpace;
    texture.wrapS=texture.wrapT=THREE.RepeatWrapping;
    texture.magFilter=THREE.LinearFilter;
    if(!(texture instanceof THREE.CompressedTexture))texture.minFilter=THREE.LinearMipmapLinearFilter;texture.anisotropy=4;
    if(!(texture instanceof THREE.CompressedTexture)){texture.generateMipmaps=true;texture.needsUpdate=true;}cache.set(pattern,texture);
   }
   let maps=reliefCache.get(pattern);
   if(!maps){const pixels=substrateMaps(pattern);maps={normalMap:photoTexture((pattern+"-normal.jpg") as ArchitecturalMap)??linearTexture(pixels.normal,256),roughnessMap:photoTexture((pattern+"-rough.jpg") as ArchitecturalMap)??linearTexture(pixels.roughness,256)};reliefCache.set(pattern,maps);}
   return {texture,...maps,repeat:patternRepeat(pattern)};
  },
  dispose(){for(const texture of cache.values())texture.dispose();cache.clear();for(const maps of reliefCache.values()){maps.normalMap.dispose();maps.roughnessMap.dispose();}reliefCache.clear();}
 };
}
export type WallTextureLibrary=ReturnType<typeof createWallTextureLibrary>;
