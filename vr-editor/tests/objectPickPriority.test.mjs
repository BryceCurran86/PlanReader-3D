import test from "node:test";
import assert from "node:assert/strict";
import {chooseVisibleObject} from "../src/objectPickPriority.ts";
const c=(target,distance,priority=0)=>({target,distance,priority});
test("nearer slab wins over a distant editable fixture",()=>assert.equal(chooseVisibleObject([c("fixture",3),c("slab",1,1)],3,4),"slab"));
test("wall obstruction and VR reach prevent through-wall and remote picks",()=>{
 assert.equal(chooseVisibleObject([c("slab",3)],1,4),null);
 assert.equal(chooseVisibleObject([c("fixture",5)],Infinity,4),null);
 assert.equal(chooseVisibleObject([c("fixture",5)],Infinity,60),"fixture");
});
test("surface wins coincident tie and invalid distances are ignored",()=>{
 assert.equal(chooseVisibleObject([c("slab",1,1),c("door",1.001)],2,4),"door");
 assert.equal(chooseVisibleObject([c("bad",NaN),c("negative",-1)],Infinity,4),null);
});
