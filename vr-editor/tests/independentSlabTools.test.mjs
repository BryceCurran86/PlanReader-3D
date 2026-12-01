import test from "node:test";
import assert from "node:assert/strict";
import {addIndependentSlab,adjustIndependentSlab,validSlab,slabVolume,SLAB_KINDS} from "../src/independentSlabs.ts";

test("all slab types create independently at the selected floor and location",()=>{
 let slabs=[];
 for(const kind of SLAB_KINDS)slabs=addIndependentSlab(slabs,kind,"ground",kind,2,-4);
 assert.equal(slabs.length,4);
 assert.ok(slabs.every(s=>validSlab(s)&&s.levelId==="ground"&&s.x===2&&s.z===-4&&slabVolume(s)===.9));
 assert.equal(addIndependentSlab(slabs,"house","ground","house",0,0),slabs);
 assert.equal(addIndependentSlab(slabs,"invalid","","house",0,0),slabs);
 assert.equal(addIndependentSlab(slabs,"invalid","ground","house",NaN,0),slabs);
});
test("slab dimensions and translation change without changing another field or input",()=>{
 const [s]=addIndependentSlab([],"a","ground","garage",1,2);
 const next=adjustIndependentSlab(s,"widthM",.25);
 assert.equal(next.widthM,3.25);
 assert.equal(next.depthM,3);
 assert.equal(s.widthM,3);
 assert.equal(adjustIndependentSlab(next,"thicknessMm",25).thicknessMm,125);
 assert.equal(adjustIndependentSlab(next,"x",-.25).x,.75);
 assert.equal(adjustIndependentSlab(next,"z",.25).z,2.25);
 assert.equal(adjustIndependentSlab(next,"widthM",-10),next);
 assert.equal(adjustIndependentSlab(next,"thicknessMm",NaN),next);
});
test("slab count is bounded",()=>{
 let slabs=[];
 for(let i=0;i<100;i++)slabs=addIndependentSlab(slabs,String(i),"ground","house",0,0);
 assert.equal(slabs.length,100);
 assert.equal(addIndependentSlab(slabs,"overflow","ground","house",0,0),slabs);
});
