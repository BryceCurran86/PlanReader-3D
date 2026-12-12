import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {UHD8K,desktopResolutionScale,highResolutionShadowSize,architecturalAnisotropy,captureTiles,render8kReview} from "../src/highResolutionGraphics.ts";
import {createMaterialDetailLibrary} from "../src/materialDetail.ts";
test("native 8K desktop sampling respects GPU, pixel budget, software and existing XR shadow limits",()=>{
 assert.equal(desktopResolutionScale(1920,1080,4,"high",8192),4);
 assert.equal(desktopResolutionScale(7680,4320,2,"high",8192),1);
 assert.equal(desktopResolutionScale(1920,1080,4,"high",4096),4096/1920);
 assert.equal(desktopResolutionScale(1920,1080,4,"high",8192,true),.5);
 assert.equal(desktopResolutionScale(1920,1080,4,"balanced",8192),1.5);
 assert.equal(highResolutionShadowSize("high",false,false,8192),4096);
 assert.equal(highResolutionShadowSize("high",true,false,8192),2048);
 assert.equal(highResolutionShadowSize("high",false,false,1024),1024);
 assert.equal(architecturalAnisotropy(32),16);assert.equal(architecturalAnisotropy(4),4);
});
test("8K capture exactly covers target without overlaps and preserves live camera and renderer on success/failure",()=>{
 const tiles=captureTiles(),area=tiles.reduce((n,t)=>n+t.width*t.height,0);
 assert.equal(area,7680*4320);assert.equal(tiles.length,12);
 for(let i=0;i<tiles.length;i++)for(let j=i+1;j<tiles.length;j++){
  const a=tiles[i],b=tiles[j];assert.ok(a.x+a.width<=b.x||b.x+b.width<=a.x||a.y+a.height<=b.y||b.y+b.height<=a.y);
 }
 const camera=new THREE.PerspectiveCamera(65,1.5,.01,500);camera.position.set(1,2,3);const original=camera.toJSON();
 const size=new THREE.Vector2(800,600);let ratio=1.5,count=0,fail=false,draws=[];
 const renderer={xr:{isPresenting:false},capabilities:{maxTextureSize:8192},domElement:{},getSize:v=>v.copy(size),getPixelRatio:()=>ratio,getViewport:v=>v.set(0,0,800,600),getScissor:v=>v.set(0,0,800,600),getScissorTest:()=>false,getRenderTarget:()=>null,setRenderTarget(){},setPixelRatio:v=>ratio=v,setSize:(w,h)=>size.set(w,h),setViewport(){},setScissor(){},setScissorTest(){},getContext:()=>({isContextLost:()=>false}),render(scene,view){count++;if(view!==camera){assert.ok(view.view.enabled);if(fail)throw Error("tile failed");}}};
 const canvas={getContext:()=>({drawImage:(...args)=>draws.push(args.slice(1))})};
 render8kReview(renderer,new THREE.Scene(),camera,canvas);
 assert.equal(canvas.width,UHD8K.width);assert.equal(canvas.height,UHD8K.height);assert.equal(draws.length,12);assert.equal(count,13);
 assert.deepEqual(size.toArray(),[800,600]);assert.equal(ratio,1.5);assert.deepEqual(camera.toJSON(),original);
 fail=true;assert.throws(()=>render8kReview(renderer,new THREE.Scene(),camera,canvas),/tile failed/);assert.deepEqual(size.toArray(),[800,600]);assert.equal(ratio,1.5);
 renderer.xr.isPresenting=true;assert.throws(()=>render8kReview(renderer,new THREE.Scene(),camera,canvas),/Exit VR/);
});
test("shared roof/tile/stone details gain four times the texel count without enlarging all maps",()=>{
 const high=createMaterialDetailLibrary(true),normal=createMaterialDetailLibrary();
 assert.equal(high.get("roof").normalMap.image.width,512);assert.equal(high.get("tile").map.image.width,512);
 assert.equal(high.get("stone").roughnessMap.image.width,512);assert.equal(high.get("plaster").map.image.width,256);
 assert.equal(normal.get("roof").map.image.width,256);assert.equal(high.get("roof"),high.get("roof"));
 high.dispose();normal.dispose();
});
