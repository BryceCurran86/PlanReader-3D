/** Hardware-bounded presentation settings, never a change to model coordinates. */
import type {RenderQuality} from "./visualRealism.ts";
import * as THREE from "three";
export const UHD8K={width:7680,height:4320} as const;
export function desktopResolutionScale(width:number,height:number,dpr:number,quality:RenderQuality,limit:number,software=false){
 if(![width,height,dpr,limit].every(Number.isFinite)||Math.min(width,height,dpr,limit)<=0)return 1;
 const requested=Math.min(dpr,quality==="high"?4:quality==="balanced"?1.5:1,software?.5:Infinity);
 return Math.min(requested,limit/width,limit/height,Math.sqrt(UHD8K.width*UHD8K.height/(width*height)));
}
export function highResolutionShadowSize(quality:RenderQuality,xr:boolean,software:boolean,maxTexture:number){
 const requested=quality==="high"?(xr||software?2048:4096):quality==="balanced"?1024:512;
 return Math.max(1,Math.min(requested,2**Math.floor(Math.log2(Math.max(1,maxTexture)))));
}
export function architecturalAnisotropy(max:number){return Number.isFinite(max)?Math.max(1,Math.min(16,Math.floor(max))):1;}
export function captureTiles(width=UHD8K.width as number,height=UHD8K.height as number,tile=1920){
 if(![width,height,tile].every(Number.isSafeInteger)||Math.min(width,height,tile)<1||width>7680||height>4320||tile>2048)throw Error("Unsupported capture size");
 const out:{x:number;y:number;width:number;height:number}[]=[];
 for(let y=0;y<height;y+=tile)for(let x=0;x<width;x+=tile)out.push({x,y,width:Math.min(tile,width-x),height:Math.min(tile,height-y)});
 return out;
}
/** Render real off-axis tiles, not a stretched screenshot. Never touch the XR
 * framebuffer or live camera; restore renderer state even on allocation failure. */
export function render8kReview(renderer:THREE.WebGLRenderer,scene:THREE.Scene,camera:THREE.PerspectiveCamera,canvas:HTMLCanvasElement){
 if(renderer.xr.isPresenting)throw Error("Exit VR before 8K export");
 const {width,height}=UHD8K;
 canvas.width=width;canvas.height=height;
 const ctx=canvas.getContext("2d");if(!ctx)throw Error("8K canvas unavailable");
 const previousSize=renderer.getSize(new THREE.Vector2()),ratio=renderer.getPixelRatio(),viewport=renderer.getViewport(new THREE.Vector4()),scissor=renderer.getScissor(new THREE.Vector4()),scissorTest=renderer.getScissorTest();
 const previousTarget=renderer.getRenderTarget();
 const view=camera.clone();view.aspect=width/height;view.clearViewOffset();view.updateProjectionMatrix();
 const limit=Math.min(1920,renderer.capabilities.maxTextureSize);
 if(limit<256)throw Error("GPU tile size too small for 8K capture");
 try{
  renderer.setRenderTarget(null);renderer.setPixelRatio(1);renderer.setScissorTest(false);
  for(const t of captureTiles(width,height,limit)){
   renderer.setSize(t.width,t.height,false);
   view.setViewOffset(width,height,t.x,t.y,t.width,t.height);
   renderer.render(scene,view);if(renderer.getContext().isContextLost())throw Error("GPU context lost during 8K capture");ctx.drawImage(renderer.domElement,t.x,t.y,t.width,t.height);
  }
 }finally{
  renderer.setPixelRatio(ratio);renderer.setSize(previousSize.x,previousSize.y,false);
  renderer.setRenderTarget(previousTarget);renderer.setViewport(viewport);renderer.setScissor(scissor);renderer.setScissorTest(scissorTest);
  renderer.render(scene,camera);
 }
}
