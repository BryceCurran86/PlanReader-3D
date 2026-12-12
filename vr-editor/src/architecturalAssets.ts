import {KTX2Loader} from "three/addons/loaders/KTX2Loader.js";
import * as THREE from "three";
import {architecturalAnisotropy} from "./highResolutionGraphics.ts";
import {plankAtlasPixels} from "./plankAtlas.ts";
export type ArchitecturalMap="vinyl-colour.jpg"|"vinyl-normal.jpg"|"vinyl-rough.jpg"|"brick-normal.jpg"|"brick-rough.jpg"|"concrete-normal.jpg"|"concrete-rough.jpg"|"block-colour.jpg"|"block-normal.jpg"|"block-rough.jpg"|"cladding-colour.jpg"|"cladding-normal.jpg"|"cladding-rough.jpg"|"plywood-colour.jpg"|"plywood-normal.jpg"|"plywood-rough.jpg"|"plaster-colour.jpg"|"wood-colour.jpg"|"wood-normal.jpg"|"wood-rough.jpg"|"plaster-normal.jpg"|"plaster-rough.jpg"|"grass-colour.jpg"|"tile-colour.jpg"|"tile-normal.jpg"|"fabric-colour.jpg"|"fabric-normal.jpg"|"concrete-colour.jpg"|"brick-colour.jpg";
export const architecturalAssetUrl=(name:ArchitecturalMap|"outdoor.hdr")=>new URL("architectural-assets/"+name,document.baseURI).href;
let compression:{loader:KTX2Loader;cache:Map<string,Promise<THREE.CompressedTexture>>;disposed:boolean;anisotropy:number}|null=null;
export function startArchitecturalCompression(renderer:THREE.WebGLRenderer){
 const session={loader:new KTX2Loader().setTranscoderPath(new URL("basis/",document.baseURI).href).setWorkerLimit(2).detectSupport(renderer),cache:new Map<string,Promise<THREE.CompressedTexture>>(),disposed:false,anisotropy:architecturalAnisotropy(renderer.capabilities.getMaxAnisotropy())};
 compression=session;
 return {loader:session.loader,dispose(){session.disposed=true;if(compression===session)compression=null;for(const task of session.cache.values())void task.then(t=>t.dispose()).catch(()=>{});session.cache.clear();session.loader.dispose();}};
}
function compressedPhoto(name:ArchitecturalMap,plank:boolean,session:NonNullable<typeof compression>){
 const normal=name.includes("normal"),colour=name.includes("colour"),pixel=normal?[128,128,255,255]:name==="grass-colour.jpg"?[99,125,69,255]:colour?[238,238,238,255]:[255,255,255,255];
 const texture=new THREE.CompressedTexture([{data:new Uint8Array(pixel),width:1,height:1}],1,1,THREE.RGBAFormat as unknown as THREE.CompressedPixelFormat,THREE.UnsignedByteType);
 texture.colorSpace=colour?THREE.SRGBColorSpace:THREE.NoColorSpace;texture.wrapS=texture.wrapT=THREE.RepeatWrapping;texture.anisotropy=session.anisotropy;texture.minFilter=THREE.LinearFilter;texture.needsUpdate=true;
 let disposed=false;const onDispose=()=>{disposed=true;};texture.addEventListener("dispose",onDispose);
 const key=name.replace(".jpg",plank?"-plank.ktx2":".ktx2");
 let task=session.cache.get(key);
 if(!task){task=session.loader.loadAsync(new URL("compressed-assets/"+key,document.baseURI).href);session.cache.set(key,task);}
 const replace=()=>{texture.removeEventListener("dispose",onDispose);texture.dispose();texture.addEventListener("dispose",onDispose);};
 void task.then(loaded=>{
  if(disposed||session.disposed)return;replace();texture.source=loaded.source;texture.mipmaps=loaded.mipmaps;texture.format=loaded.format;texture.type=loaded.type;texture.minFilter=loaded.minFilter;texture.magFilter=loaded.magFilter;texture.needsUpdate=true;
  document.documentElement.setAttribute("data-photo-"+name.replace(".jpg",""),"loaded");document.documentElement.setAttribute("data-ktx2-"+key.replace(".ktx2",""),String(loaded.format));
 }).catch(()=>{void sourceFor(name,plank).then(canvas=>{
  if(disposed||session.disposed)return;const ctx=canvas.getContext("2d");if(!ctx)return;const w=canvas.width,h=canvas.height,data=ctx.getImageData(0,0,w,h).data,flipped=new Uint8Array(data.length);
  for(let y=0;y<h;y++)flipped.set(data.subarray(y*w*4,(y+1)*w*4),(h-y-1)*w*4);
  replace();texture.image={width:w,height:h};texture.mipmaps=[{data:flipped,width:w,height:h}];texture.format=THREE.RGBAFormat as unknown as THREE.CompressedPixelFormat;texture.minFilter=THREE.LinearFilter;texture.needsUpdate=true;
  document.documentElement.setAttribute("data-photo-"+name.replace(".jpg",""),"loaded");
 }).catch(error=>console.error("Local photographic map unavailable",name,error));});
 return texture;
}
const images=new Map<string,Promise<HTMLCanvasElement>>();
// Separate Texture wrappers retain per-material disposal/UV ownership, while
// Three can share the actual GPU allocation for identical Source+sampler keys.
const sharedSources=new WeakMap<HTMLCanvasElement,THREE.CanvasTexture["source"]>();
function sourceFor(name:ArchitecturalMap,plank=false){
 const key=plank?name+":plank-atlas":name;
 let pending=images.get(key);
 if(!pending){
  pending=new Promise<HTMLCanvasElement>((resolve,reject)=>{
   const image=new Image();
   image.onload=()=>{
    try{
     // CanvasTexture requires a canvas consistently, including after asynchronous load.
     const canvas=document.createElement("canvas");
     canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
     const ctx=canvas.getContext("2d");
     if(!ctx||canvas.width<1||canvas.height<1)throw Error("Cannot decode photographic map: "+name);
     ctx.drawImage(image,0,0);
     if(name.endsWith("-colour.jpg")&&name!=="grass-colour.jpg"){
      // Neutralize photographed diffuse hue while retaining grain for editable colourways.
      const p=ctx.getImageData(0,0,canvas.width,canvas.height);
      let mean=0;for(let i=0;i<p.data.length;i+=4)mean+=.2126*p.data[i]+.7152*p.data[i+1]+.0722*p.data[i+2];
      mean=Math.max(1,mean/(p.data.length/4));
      for(let i=0;i<p.data.length;i+=4){const v=.2126*p.data[i]+.7152*p.data[i+1]+.0722*p.data[i+2];const shade=Math.max(0,Math.min(255,220+(v-mean)*.85));p.data[i]=p.data[i+1]=p.data[i+2]=shade;}
      ctx.putImageData(p,0,0);
     }
     if(plank){
      const atlas=document.createElement("canvas");atlas.width=atlas.height=512;
      const target=atlas.getContext("2d");if(!target)throw Error("Cannot allocate plank atlas");
      const data=ctx.getImageData(0,0,canvas.width,canvas.height);
      const channel=name.includes("normal")?"normal":name.includes("rough")?"roughness":"colour";
      const pixels=plankAtlasPixels(data.data,canvas.width,canvas.height,channel,512);
      const output=target.createImageData(512,512);output.data.set(pixels);target.putImageData(output,0,0);resolve(atlas);
     }else resolve(canvas);
    }catch(error){reject(error);}
   };
   image.onerror=()=>reject(Error("Missing local photographic asset: "+name));
   image.src=architecturalAssetUrl(name);
  });
  images.set(key,pending);
  const requested=pending;
  void requested.catch(()=>{if(images.get(key)===requested)images.delete(key);});
 }
 return pending;
}
/** Node geometry tests retain deterministic procedural material maps. In the browser
 * every photographic asset is served from the packaged local build, not a CDN. */
export function photoTexture(name:ArchitecturalMap,plank=false):THREE.Texture|null{
 if(typeof Image==="undefined"||typeof document==="undefined")return null;
 if(compression)return compressedPhoto(name,plank,compression);
 const canvas=document.createElement("canvas");canvas.width=canvas.height=1;
 const ctx=canvas.getContext("2d");if(!ctx)return null;
 const normal=name.includes("normal"),colour=name.includes("colour");
 ctx.fillStyle=normal?"#8080ff":name==="grass-colour.jpg"?"#637d45":colour?"#eeeeee":"#ffffff";ctx.fillRect(0,0,1,1);
 const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=colour?THREE.SRGBColorSpace:THREE.NoColorSpace;
 texture.wrapS=texture.wrapT=THREE.RepeatWrapping;texture.anisotropy=8;texture.magFilter=THREE.LinearFilter;texture.minFilter=THREE.LinearMipmapLinearFilter;
 let disposed=false;const onDispose=()=>{disposed=true;};texture.addEventListener("dispose",onDispose);
 void sourceFor(name,plank).then(source=>{
  if(disposed)return;
  // Release the 1px placeholder GPU allocation before uploading a larger image.
  // Temporarily detach our listener: this is a storage refresh, not owner disposal.
  texture.removeEventListener("dispose",onDispose);
  texture.dispose();
  texture.addEventListener("dispose",onDispose);
  const shared=sharedSources.get(source);
  if(shared)texture.source=shared;
  else{texture.image=source;sharedSources.set(source,texture.source);}
  texture.needsUpdate=true;
  document.documentElement.setAttribute("data-photo-"+name.replace(".jpg",""),"loaded");
 }).catch(error=>{console.error("Local photographic map unavailable",name,error);});
 return texture;
}
