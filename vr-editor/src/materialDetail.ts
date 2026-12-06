import * as THREE from "three";
import {photoTexture} from "./architecturalAssets.ts";
import {plankAtlasPixels} from "./plankAtlas.ts";
export type DetailPattern="plaster"|"plank"|"grain"|"tile"|"woven"|"fleck"|"stone"|"roof"|"roof-tile"|"concrete";
const SIZE=256;
const noise=(x:number,y:number)=>{let h=Math.imul(x+197,374761393)^Math.imul(y+123,668265263);h=Math.imul(h^(h>>>13),1274126177);return ((h^(h>>>16))>>>0)/4294967295;};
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
   shade=246+cloud*2.4+n*3;height=128+cloud*3+fine*18;
  }else if(pattern==="plank"||pattern==="grain"){
   const warp=.012*Math.sin(v*2*Math.PI)+.005*Math.sin(v*6*Math.PI);
   const ring=Math.sin((u+warp)*Math.PI*2*13+Math.sin(v*2*Math.PI)*.7);
   const grain=Math.sin((u+warp*.6)*Math.PI*2*49+Math.sin(v*4*Math.PI));
   const broad=Math.sin(u*Math.PI*2*3+Math.sin(v*Math.PI*2)*.7);
   const pore=Math.pow(Math.max(0,ring),12);
   shade=226+broad*9+ring*7+grain*3-pore*13+n*5;height=143+ring*9+grain*4-pore*10;
   if(pattern==="plank"&&(u<.008||v<.004)){shade=142;height=91;}
  }else if(pattern==="tile"){
   const edge=Math.min(u,v,1-u,1-v),grout=edge<.004;
   const cloud=Math.cos(u*Math.PI*4+Math.sin(v*Math.PI*2))*Math.cos(v*Math.PI*6);
   shade=grout?177+n*9:239+cloud*6+n*4;height=grout?92:190+Math.min(1,edge/.018)*16;
  }else if(pattern==="woven"){
   const thread=(Math.sin(u*Math.PI*64)*Math.sin(v*Math.PI*64)+1)*.5;
   shade=224+thread*12+n*8;height=116+thread*42+fine*8;
  }else if(pattern==="fleck"||pattern==="stone"){
   // Continuous, branching mineral veins instead of a repeated single sine stripe.
   const tau=Math.PI*2;
   const warp=.34*Math.sin(tau*v)+.12*Math.sin(tau*(u+2*v));
   const vein=Math.sin(tau*(2*u+v+warp));
   const secondary=Math.sin(tau*(3*u-2*v+.19*Math.sin(tau*(u+v))));
   const mineral=Math.pow(Math.max(0,vein),24)+.38*Math.pow(Math.max(0,secondary),38);
   shade=pattern==="stone"?235-mineral*62+4*Math.cos(tau*(u-v))+n*6:221+n*28;
   height=pattern==="stone"?180-mineral*9+fine*3:115+fine*50;
  }else if(pattern==="concrete"){
   // Subtle trowelled mottling and fine aggregate; tileable at the edges.
   const tau=Math.PI*2,cloud=Math.sin(tau*u*3+Math.sin(tau*v*2))*Math.cos(tau*v*3)+.4*Math.cos(tau*(u*5+v*4));
   const pore=fine>.985?18:0;shade=224+cloud*8+n*8-pore;height=136+cloud*5+fine*18-pore;
  }else if(pattern==="roof-tile"){
   const edge=Math.min(u,1-u),lap=Math.min(v,1-v),profile=Math.pow(Math.max(0,Math.sin(Math.PI*u)),2);
   shade=219+profile*14+n*8-(lap<.025?32:0)-(edge<.016?20:0);height=115+profile*76+(v<.04?35:0);
  }else if(pattern==="roof"){
   const rib=Math.pow(Math.max(0,Math.cos(u*Math.PI*2)),12);
   shade=235-8*rib+n*3;height=132+rib*105;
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
 const base:Record<DetailPattern,number>={plaster:.83,plank:.57,grain:.48,tile:.34,woven:.91,fleck:.78,stone:.42,roof:.48,"roof-tile":.82,concrete:.86};
 const strength=pattern==="plaster"?.35:pattern==="roof"||pattern==="roof-tile"?2.1:1.15;
 const at=(x:number,y:number)=>relief[((y+size)%size*size+(x+size)%size)*4]/255;
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const dx=(at(x-1,y)-at(x+1,y))*strength,dy=(at(x,y-1)-at(x,y+1))*strength,len=Math.hypot(dx,dy,1),i=(y*size+x)*4;
  normal[i]=clamp(127.5*(1+dx/len));normal[i+1]=clamp(127.5*(1+dy/len));normal[i+2]=clamp(127.5*(1+1/len));normal[i+3]=255;
  const r=clamp(255*Math.max(.12,Math.min(.98,base[pattern]+(at(x,y)-.5)*.14+Math.hypot(dx,dy)*.10)));
  roughness[i]=roughness[i+1]=roughness[i+2]=r;roughness[i+3]=255;
 }
 return {normal,roughness};
}
type DetailMaps=Record<"map"|"bumpMap"|"normalMap"|"roughnessMap",THREE.Texture>;
// CPU pixels are immutable private templates; each caller keeps its own
// texture wrappers and sampler settings. No reduction in map resolution.
const templates=new Map<string,{size:number;albedo:Uint8Array;relief:Uint8Array;normal:Uint8Array;roughness:Uint8Array}>();
function detailTemplate(pattern:DetailPattern,plank=false){
 const key=plank?"plank-atlas":pattern;
 let cached=templates.get(key);if(cached)return cached;
 const p=detailPixels(pattern),m=microSurfaceFromRelief(pattern,SIZE,p.relief);
 cached=plank?{size:512,albedo:plankAtlasPixels(p.albedo,SIZE,SIZE,"colour",512),relief:plankAtlasPixels(p.relief,SIZE,SIZE,"relief",512),
  normal:plankAtlasPixels(m.normal,SIZE,SIZE,"normal",512),roughness:plankAtlasPixels(m.roughness,SIZE,SIZE,"roughness",512)}
  :{size:SIZE,...p,...m};
 templates.set(key,cached);return cached;
}
function mapsFromTemplate(p:ReturnType<typeof detailTemplate>):DetailMaps{
 return {map:texture(p.albedo.slice(),THREE.SRGBColorSpace,p.size),bumpMap:texture(p.relief.slice(),THREE.NoColorSpace,p.size),
  normalMap:texture(p.normal.slice(),THREE.NoColorSpace,p.size),roughnessMap:texture(p.roughness.slice(),THREE.NoColorSpace,p.size)};
}
export function materialDetailMaps(pattern:DetailPattern):DetailMaps{return mapsFromTemplate(detailTemplate(pattern));}
/** Fallback retains the very same board dimensions and stagger as photo atlases. */
export function plankDetailMaps():DetailMaps{return mapsFromTemplate(detailTemplate("grain",true));}
export function createMaterialDetailLibrary(){
 const cache=new Map<DetailPattern,DetailMaps>();
 function get(pattern:DetailPattern){
  const cached=cache.get(pattern);
  if(cached)return cached;
  const maps=materialDetailMaps(pattern);
  const replace=(key:keyof DetailMaps,name:Parameters<typeof photoTexture>[0])=>{
   const photo=photoTexture(name);
   if(photo){maps[key].dispose();maps[key]=photo;}
  };
  if(pattern==="grain"){
   replace("map","wood-colour.jpg");replace("normalMap","wood-normal.jpg");replace("roughnessMap","wood-rough.jpg");
  }else if(pattern==="plaster"){
   replace("normalMap","plaster-normal.jpg");replace("roughnessMap","plaster-rough.jpg");
  }else if(pattern==="tile"){
   replace("map","tile-colour.jpg");replace("normalMap","tile-normal.jpg");
  }else if(pattern==="woven"){
   replace("map","fabric-colour.jpg");replace("normalMap","fabric-normal.jpg");
  }else if(pattern==="concrete")replace("map","concrete-colour.jpg");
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
