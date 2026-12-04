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


test("pick tolerance is anchored to nearest eligible hit, independent of order",()=>{
 const hits=[c("nearest",1,2),c("inside",1.0015,1),c("outside",1.003,0)];
 for(const order of [hits,[...hits].reverse(),[hits[1],hits[2],hits[0]]])assert.equal(chooseVisibleObject(order,Infinity,4),"inside");
});
test("non-finite priorities and invalid tolerance do not bypass reach or obstruction",()=>{
 assert.equal(chooseVisibleObject([c("invalid",.5,NaN),c("valid",1)],2,4),"valid");
 for(const tolerance of [NaN,Infinity,-1])assert.equal(chooseVisibleObject([c("behind",3)],1,4,tolerance),null);
 assert.equal(chooseVisibleObject([c("far",4.0001,0),c("near",4,1)],Infinity,4),"near");
});
test("large hit sets avoid spread and sorting limits while preserving priority",()=>{
 const hits=Array.from({length:150000},(_,i)=>c(i,2+i/100000,1));
 hits.push(c("winner",2.001,0));
 assert.equal(chooseVisibleObject(hits,Infinity,4),"winner");
});
