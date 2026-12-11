import test from "node:test";
import assert from "node:assert/strict";
import {planPresentationFrame} from "../src/planPresentationFrame.ts";
test("off-origin house and ground use the same centre without changing plan coordinates",()=>{
 const house={minX:0,maxX:31,minZ:0,maxZ:12},before=JSON.stringify(house),f=planPresentationFrame(house);
 assert.equal(f.x,15.5);assert.equal(f.z,6);assert.equal(f.gridScale,1);
 assert.equal(JSON.stringify(house),before);
 assert.ok(f.floorWidth>=37&&f.floorDepth>=18);
 const moved=planPresentationFrame({minX:-20,maxX:11,minZ:100,maxZ:112});
 assert.equal(moved.x,-4.5);assert.equal(moved.z,106);assert.equal(moved.overviewHeight,f.overviewHeight);
});
test("asymmetric registered site expands grid but never changes house or site position",()=>{
 const house={minX:0,maxX:31,minZ:0,maxZ:12},site={minX:-40,maxX:34,minZ:-4,maxZ:20},before=JSON.stringify(site);
 const f=planPresentationFrame(house,site);
 assert.equal(f.x,15.5);assert.equal(f.z,6);assert.ok(f.gridScale*25>=55.5);
 assert.equal(JSON.stringify(site),before);assert.equal(planPresentationFrame(null,site),null);
});
