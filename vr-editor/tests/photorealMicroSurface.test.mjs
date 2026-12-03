import test from "node:test";
import assert from "node:assert/strict";
import {microSurfacePixels,materialDetailMaps} from "../src/materialDetail.ts";
import {NoColorSpace,SRGBColorSpace} from "three";
test("material microstructure is deterministic, opaque and has upward tangent normals",()=>{
 for(const pattern of ["plaster","plank","grain","tile","woven","fleck","stone","roof","roof-tile","concrete"]){
  const a=microSurfacePixels(pattern,32);
  assert.deepEqual(a,microSurfacePixels(pattern,32));
  assert.equal(a.normal.length,4096);
  for(let i=0;i<a.normal.length;i+=4){assert.ok(a.normal[i+2]>=128);assert.equal(a.normal[i+3],255);assert.equal(a.roughness[i+3],255);assert.equal(a.roughness[i],a.roughness[i+1]);}
 }
});
test("tile is smoother than concrete and maps use correct colour spaces",()=>{
 const average=a=>a.reduce((s,v,i)=>s+(i%4===0?v:0),0)/(a.length/4);
 assert.ok(average(microSurfacePixels("tile",32).roughness)<average(microSurfacePixels("concrete",32).roughness));
 const maps=materialDetailMaps("roof");assert.equal(maps.map.colorSpace,SRGBColorSpace);assert.equal(maps.normalMap.colorSpace,NoColorSpace);assert.equal(maps.roughnessMap.colorSpace,NoColorSpace);
 Object.values(maps).forEach(t=>t.dispose());
});
