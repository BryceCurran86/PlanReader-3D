import * as THREE from "three";
import {plankAtlasPixels} from "./plankAtlas.ts";
export type ArchitecturalMap="wood-colour.jpg"|"wood-normal.jpg"|"wood-rough.jpg"|"plaster-normal.jpg"|"plaster-rough.jpg"|"grass-colour.jpg"|"tile-colour.jpg"|"tile-normal.jpg"|"fabric-colour.jpg"|"fabric-normal.jpg"|"concrete-colour.jpg"|"brick-colour.jpg";
export const architecturalAssetUrl=(name:ArchitecturalMap|"outdoor.hdr")=>new URL("architectural-assets/"+name,document.baseURI).href;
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
