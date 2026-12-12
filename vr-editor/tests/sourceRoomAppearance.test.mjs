import test from "node:test";
import assert from "node:assert/strict";
import {sourceRoomFinishBatches,previewSlabTop,renderSourceRoomFinishes} from "../src/sourceRoomAppearance.ts";
import {createMaterialDetailLibrary} from "../src/materialDetail.ts";
import {triangleArea} from "../src/floorFinishRegions.ts";
const room=(id,finish,x=0)=>({proposalId:id,scopeKey:"a",levelId:"l",previewFloorFinish:finish,start:[x,0],end:[x+2,2],heightM:2.7,polygon:[[x,0],[x+2,0],[x+2,2],[x,2]]});
test("Imported floors batch by material, clip to physical slab and omit unknown finish",()=>{
 const rooms=[room("a","vinyl"),room("b","vinyl",2),room("c","tile",4),room("d",undefined,6),{...room("e","tile"),scopeKey:"other"}];
 const batches=sourceRoomFinishBatches(rooms,previewSlabTop(0,0,5,2),"l","a");
 assert.equal(batches.size,2);
 assert.ok(Math.abs(triangleArea(batches.get("vinyl"))-8)<1e-6);
 assert.ok(Math.abs(triangleArea(batches.get("tile"))-2)<1e-6);
 const details=createMaterialDetailLibrary(),group=renderSourceRoomFinishes(batches,details);
 assert.equal(group.children.length,2);
 assert.ok(group.children.every(m=>m.userData.previewOnly&&m.receiveShadow&&m.material.map&&m.material.normalMap));
 group.traverse(o=>{if(o.isMesh){o.geometry.dispose();o.material.dispose();}});details.dispose();
});
test("Existing explicit material choice and absence of a base floor suppress preview",()=>{
 assert.equal(sourceRoomFinishBatches([room("a","vinyl")],[],"l","a").size,0);
 assert.equal(sourceRoomFinishBatches([room("a","vinyl")],previewSlabTop(0,0,2,2),"l","a",new Set(["a"])).size,0);
});