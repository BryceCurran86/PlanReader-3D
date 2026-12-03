import test from "node:test";
import assert from "node:assert/strict";
import {Vector3} from "three";
import {adjustedObjectDelta,openingHandleEdit,objectPreview} from "../src/objectEditHandles.ts";
test("precision axis is constrained even with magnet off",()=>{
 const axis=new Vector3(1,0,0),delta=new Vector3(.123,.5,.7);
 assert.deepEqual(adjustedObjectDelta(delta,2,0,axis).toArray(),[.246,0,0]);
 assert.deepEqual(adjustedObjectDelta(delta,1,.1,axis).toArray(),[.1,0,0]);
 assert.deepEqual(adjustedObjectDelta(delta,1,0).toArray(),delta.toArray());
});
test("door sill and unsupported handle cannot mutate an opening",()=>{
 const wall={openings:[{openingId:"door",openingKind:"door",offsetM:1,widthM:.9,heightM:2.04,sillHeightM:0}]};
 const target={kind:"opening",wall,id:"door"};
 for(const axis of ["SILL","ROTATE","DEPTH"]){
  assert.equal(openingHandleEdit({target,tag:{axis,direction:new Vector3(0,1,0)}},new Vector3(0,.2,0)),null);
 }
 const bad=objectPreview({target,tag:{axis:"MOVE",direction:new Vector3(1,0,0)}},new Vector3(NaN,0,0));
 assert.equal(bad.valid,false);assert.equal(bad.target,target);
});
