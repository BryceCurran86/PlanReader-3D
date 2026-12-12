import * as THREE from "three";
import {photoTexture} from "./architecturalAssets.ts";
import {plankAtlasPixels} from "./plankAtlas.ts";
export type DetailPattern="vinyl"|"plaster"|"plank"|"grain"|"tile"|"woven"|"fleck"|"stone"|"roof"|"roof-tile"|"concrete";
const SIZE=256;
const noise=(x:number,y:number)=>((Math.imul(x+197,374761393)^Math.imul(y+123,668265263))>>>0)%1021/1020;
const clamp=(v:number)=>Math.max(0,Math.min(255,Math.round(v)));
/** Deterministic neutral tintable albedo and relief, bounded 256² per map.
 * Physical dimensions are assigned by the renderer UV, not by evidence. */
export function detailPixels(pattern:DetailPattern,size=SIZE){
 if(!Number.isInteger(size)||size<1||size>512)throw new RangeError("Detail texture size must be an integer from 1 to 512");
 const albedo=new Uint8Array(size*size*4),relief=new Uint8Array(size*size*4);
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const u=x/size,v=y/size,n=noise(x,y),fine=noise(x*3,y*7);
  let shade=245+n*5,height=126+fine*12;
  if(pattern==="plaster"){
   const cloud=Math.sin(u*Math.PI*8+Math.cos(v*Math.PI*6))*Math.cos(v*Math.PI*8);
   const roller=Math.sin(2*Math.PI*(u*37+.18*Math.sin(v*2*Math.PI)))*Math.sin(v*Math.PI*46);
   shade=246+cloud*1.8+n*3+roller*.7;height=128+cloud*2+fine*12+roller*5;
  }else if(pattern==="plank"||pattern==="grain"){
   const ku=Math.sin(Math.PI*(u-.62)),kv=Math.sin(Math.PI*(v-.38));
   const knot=Math.exp(-85*ku*ku-17*kv*kv);
   const warp=.012*Math.sin(v*2*Math.PI)+.005*Math.sin(v*6*Math.PI)+.075*knot*Math.sin(2*Math.PI*(u-.62));
   const ring=Math.sin((u+warp)*Math.PI*2*13+Math.sin(v*2*Math.PI)*.7);
   const grain=Math.sin((u+warp*.6)*Math.PI*2*49+Math.sin(v*4*Math.PI));
   const broad=Math.sin(u*Math.PI*2*3+Math.sin(v*Math.PI*2)*.7);
   const pore=Math.pow(Math.max(0,ring),12);
   shade=226+broad*9+ring*7+grain*3-pore*13+n*5-knot*28;height=143+ring*9+grain*4-pore*10-knot*8;
   if(pattern==="plank"&&(u<.008||v<.004)){shade=142;height=91;}
  }else if(pattern==="tile"){
   const edge=Math.min(u,v,1-u,1-v),grout=edge<.004;
   const cloud=Math.cos(u*Math.PI*4+Math.sin(v*Math.PI*2))*Math.cos(v*Math.PI*6);
   shade=grout?185+n*6:239+cloud*5+n*4;height=grout?92:112+94*Math.min(1,(edge-.004)/.012);
  }else if(pattern==="woven"){
   const thread=(Math.sin(u*Math.PI*64)*Math.sin(v*Math.PI*64)+1)*.5;
   shade=224+thread*12+n*8;height=116+thread*42+fine*8;
  }else if(pattern==="fleck"||pattern==="stone"){
   // Continuous, branching mineral veins instead of a repeated single sine stripe.
   const tau=Math.PI*2;
   const warp=.34*Math.sin(tau*v)+.12*Math.sin(tau*(u+2*v))+.055*Math.sin(tau*(5*u-3*v));
   const vein=Math.sin(tau*(2*u+v+warp));
   const secondary=Math.sin(tau*(3*u-2*v+.19*Math.sin(tau*(u+v))));
   const branch=Math.sin(tau*(4*u+3*v+.23*Math.sin(tau*v)+.08*Math.sin(tau*(3*u-v))));
   const mineral=Math.pow(Math.max(0,vein),24)+.38*Math.pow(Math.max(0,secondary),38)+.18*Math.pow(Math.max(0,branch),54);
   shade=pattern==="stone"?235-mineral*62+4*Math.cos(tau*(u-v))+n*6:221+n*28;
   height=pattern==="stone"?180-mineral*9+fine*3:115+fine*50;
  }else if(pattern==="vinyl"){
   const cloud=Math.sin(u*Math.PI*8)*Math.cos(v*Math.PI*6);shade=235+cloud*3+n*9;height=128+fine*5;
  }else if(pattern==="concrete"){
   // Subtle trowelled mottling and fine aggregate; tileable at the edges.
   const tau=Math.PI*2,cloud=Math.sin(tau*u*3+Math.sin(tau*v*2))*Math.cos(tau*v*3)+.4*Math.cos(tau*(u*5+v*4));
   const pore=fine>.985?18:0;shade=224+cloud*7+n*8-pore;height=136+cloud*4+fine*18-pore;
  }else if(pattern==="roof-tile"){
   const edge=Math.min(u,1-u),lap=Math.min(v,1-v),profile=Math.pow(Math.max(0,Math.sin(Math.PI*u)),2);
   shade=219+profile*14+n*8-(lap<.025?32:0)-(edge<.016?20:0);height=115+profile*76+(v<.04?35:0);
  }else if(pattern==="roof"){
   // One continuous sinusoidal corrugation at the real 76mm UV pitch.
   // Diffuse contrast remains legible at distance even on low render tiers.
   const rib=.5-.5*Math.cos(u*Math.PI*2);
   shade=210+35*rib+12*Math.sin(u*Math.PI*2)+n*3;height=65+170*rib;
  }
  const i=(y*size+x)*4;
  albedo[i]=albedo[i+1]=albedo[i+2]=clamp(shade);albedo[i+3]=255;
  relief[i]=relief[i+1]=relief[i+2]=clamp(height);relief[i+3]=255;
 }
 return {albedo,relief};
}
function texture(bytes:Uint8Array,colorSpace:THREE.ColorSpace,size=SIZE){
 const t=new THREE.DataTexture(bytes,size,size);t.colorSpace=colorSpace;
 t.wrapS=t.wrapT=THREE.RepeatWrapping;t.magFilter=THREE.LinearFilter;
 t.minFilter=THREE.LinearMipmapLinearFilter;t.generateMipmaps=true;t.anisotropy=8;t.needsUpdate=true;return t;
}
/** Tileable tangent-space normal and roughness maps from the same relief field.
 * Central differences wrap at tile boundaries; alpha remains opaque. */
export function microSurfacePixels(pattern:DetailPattern,size=SIZE){
 return microSurfaceFromRelief(pattern,size,detailPixels(pattern,size).relief);
}
function microSurfaceFromRelief(pattern:DetailPattern,size:number,relief:Uint8Array){
 const normal=new Uint8Array(relief.length),roughness=new Uint8Array(relief.length);
 const base:Record<DetailPattern,number>={vinyl:.64,plaster:.83,plank:.57,grain:.48,tile:.34,woven:.91,fleck:.78,stone:.42,roof:.48,"roof-tile":.82,concrete:.86};
 const strength=pattern==="plaster"?.35:pattern==="roof"||pattern==="roof-tile"?2.1:1.15;
 const at=(x:number,y:number)=>relief[((y+size)%size*size+(x+size)%size)*4]/255;
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  // Analytic slope of 18mm peak-to-valley corrugation over 76mm.
  // Unlike adjacent-pixel derivatives, physical normal strength is independent of texture resolution.
  const dx=pattern==="roof"?-(.018*Math.PI/.076)*Math.sin(x/size*2*Math.PI):(at(x-1,y)-at(x+1,y))*strength,dy=pattern==="roof"?0:(at(x,y-1)-at(x,y+1))*strength,len=Math.hypot(dx,dy,1),i=(y*size+x)*4;
  normal[i]=clamp(127.5*(1+dx/len));normal[i+1]=clamp(127.5*(1+dy/len));normal[i+2]=clamp(127.5*(1+1/len));normal[i+3]=255;
  const r=clamp(255*Math.max(.12,Math.min(.98,base[pattern]+(at(x,y)-.5)*.14+Math.hypot(dx,dy)*.10+(pattern==="tile"&&at(x,y)<.44?.48:0))));
  roughness[i]=roughness[i+1]=roughness[i+2]=r;roughness[i+3]=255;
 }
 return {normal,roughness};
}
type DetailMaps=Record<"map"|"bumpMap"|"normalMap"|"roughnessMap",THREE.Texture>;
export function materialDetailMaps(pattern:DetailPattern,size=SIZE):DetailMaps{
 const p=detailPixels(pattern,size),m=microSurfaceFromRelief(pattern,size,p.relief);
 return {map:texture(p.albedo,THREE.SRGBColorSpace,size),bumpMap:texture(p.relief,THREE.NoColorSpace,size),
  normalMap:texture(m.normal,THREE.NoColorSpace,size),roughnessMap:texture(m.roughness,THREE.NoColorSpace,size)};
}
/** Fallback retains the very same board dimensions and stagger as photo atlases. */
export function plankDetailMaps():DetailMaps{
 const p=detailPixels("grain"),m=microSurfaceFromRelief("grain",SIZE,p.relief);
 const size=512;
 return {map:texture(plankAtlasPixels(p.albedo,SIZE,SIZE,"colour",size),THREE.SRGBColorSpace,size),
 bumpMap:texture(plankAtlasPixels(p.relief,SIZE,SIZE,"relief",size),THREE.NoColorSpace,size),
 normalMap:texture(plankAtlasPixels(m.normal,SIZE,SIZE,"normal",size),THREE.NoColorSpace,size),
 roughnessMap:texture(plankAtlasPixels(m.roughness,SIZE,SIZE,"roughness",size),THREE.NoColorSpace,size)};
}
export function createMaterialDetailLibrary(highDetail=false){
 const cache=new Map<DetailPattern,DetailMaps>();
 function get(pattern:DetailPattern){
  const cached=cache.get(pattern);
  if(cached)return cached;
  const maps=pattern==="plank"?plankDetailMaps():materialDetailMaps(pattern,highDetail&&["tile","roof","roof-tile","stone"].includes(pattern)?512:SIZE);
  const replace=(key:keyof DetailMaps,name:Parameters<typeof photoTexture>[0])=>{
   const photo=photoTexture(name);
   if(photo){maps[key].dispose();maps[key]=photo;}
  };
  if(pattern==="plank"){
   for(const [key,name] of [["map","wood-colour.jpg"],["normalMap","wood-normal.jpg"],["roughnessMap","wood-rough.jpg"]] as const){
    const photo=photoTexture(name,true);if(photo){maps[key].dispose();maps[key]=photo;}
   }
  }else if(pattern==="grain"){
   replace("map","wood-colour.jpg");replace("normalMap","wood-normal.jpg");replace("roughnessMap","wood-rough.jpg");
  }else if(pattern==="plaster"){
   replace("map","plaster-colour.jpg");replace("normalMap","plaster-normal.jpg");replace("roughnessMap","plaster-rough.jpg");
  }else if(pattern==="tile"){
   // Keep the grout relief and roughness registered to the one-tile UV;
   // the photographed granite has its own unrelated joint pattern.
   // Use the coherent procedural set for this editable tile material.
  }else if(pattern==="woven"){
   replace("map","fabric-colour.jpg");replace("normalMap","fabric-normal.jpg");
  }else if(pattern==="vinyl"){replace("map","vinyl-colour.jpg");replace("normalMap","vinyl-normal.jpg");replace("roughnessMap","vinyl-rough.jpg");
  }else if(pattern==="concrete"){replace("map","concrete-colour.jpg");replace("normalMap","concrete-normal.jpg");replace("roughnessMap","concrete-rough.jpg");}
  cache.set(pattern,maps);
  return maps;
 }
 return {get,dispose(){for(const maps of cache.values())Object.values(maps).forEach(t=>t.dispose());cache.clear();}};
}
export type MaterialDetailLibrary=ReturnType<typeof createMaterialDetailLibrary>;
export function physicalUV(geometry:THREE.BufferGeometry,repeatX:number,repeatY:number,tangent?:readonly [number,number]){
 const p=geometry.getAttribute("position"),uv=new Float32Array(p.count*2);
 for(let i=0;i<p.count;i++){uv[i*2]=(tangent?p.getX(i)*tangent[0]+p.getZ(i)*tangent[1]:p.getX(i))/repeatX;uv[i*2+1]=(tangent?p.getY(i):p.getZ(i))/repeatY;}
 geometry.setAttribute("uv",new THREE.BufferAttribute(uv,2));
}
