import test from "node:test";
import assert from "node:assert/strict";
import {Vector3,Ray,Plane} from "three";
import {adjustedObjectDelta,openingHandleEdit,objectPreview,objectDelta,objectTags} from "../src/objectEditHandles.ts";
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

import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";

test("controller lift is excluded from planar move and rotate, not from height",()=>{
 const target={kind:"slab",slab:{id:"s",kind:"house",levelId:"ground",x:0,z:0,widthM:3,depthM:3,topM:0,thicknessMm:100}};
 const hand=new Vector3(1,1,1),ray=new Ray(new Vector3(0,5,0),new Vector3(0,-1,0));
 const d={target,tag:{axis:"MOVE",direction:new Vector3(1,0,0)},hand,origin:new Vector3(),plane:new Plane(new Vector3(0,1,0),0)};
 assert.deepEqual(objectDelta(d,ray,new Vector3(1,2,1)).toArray(),[0,0,0]);
 assert.deepEqual(objectDelta(d,ray,new Vector3(1.25,2,1.5),2).toArray(),[.5,0,1]);
 assert.deepEqual(objectDelta({...d,tag:{axis:"THICKNESS",direction:new Vector3(0,1,0)}},ray,new Vector3(1,1.5,1)).toArray(),[0,.5,0]);
});
test("rotation rejects undefined pivot and normalizes angle",()=>{
 const item=ITEM_CATALOGUE.find(i=>i.label.startsWith("Three-seat sofa"));
 const target={kind:"item",entry:{id:"s",itemId:item.id,point:[2,0,3],turn:0,rotationDeg:359}};
 const tag=objectTags(target).find(t=>t.axis==="ROTATE");
 const x=tag.point.x-2,z=tag.point.z-3;
 assert.equal(objectPreview({target,tag},new Vector3(-x,0,-z)).valid,false);
 const result=objectPreview({target,tag},new Vector3(z-x,0,-x-z));
 assert.equal(result.valid,true);
 assert.ok(Math.abs(result.target.entry.rotationDeg-89)<1e-8);
});
