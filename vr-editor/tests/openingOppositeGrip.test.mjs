import test from "node:test";
import assert from "node:assert/strict";
import {objectTags,objectPreview} from "../src/objectEditHandles.ts";
const opening={openingId:"window",openingKind:"window",offsetM:1,widthM:1,heightM:1,sillHeightM:.8};
const wall={proposalId:"wall",levelId:"ground",start:[0,0],end:[5,0],heightM:2.7,openings:[opening,{...opening,openingId:"neighbor",offsetM:.2,widthM:.5}]};
const target={kind:"opening",wall,id:"window"};
test("opposite jamb preserves right edge and original opening",()=>{
 const tag=objectTags(target).find(t=>t.axis==="WIDTH"&&t.opposite);
 assert.ok(tag);
 for(const amount of [.2,-.2]){
  const result=objectPreview({target,tag},tag.direction.clone().multiplyScalar(amount));
  assert.equal(result.valid,true);
  const next=result.target.wall.openings[0];
  assert.ok(Math.abs(next.offsetM+next.widthM-2)<1e-9);
  assert.ok(Math.abs(next.widthM-1-amount)<1e-9);
  assert.equal(result.target.wall.openings[1],wall.openings[1]);
  assert.equal(opening.offsetM,1);
 }
});
test("opposite jamb rejects overlap, outside host and collapsed width",()=>{
 const tag=objectTags(target).find(t=>t.axis==="WIDTH"&&t.opposite);
 for(const amount of [.5,1.2,-1]){
  const result=objectPreview({target,tag},tag.direction.clone().multiplyScalar(amount));
  assert.equal(result.valid,false);
  assert.equal(result.target,target);
 }
});

test("lower window grip changes height and sill atomically while keeping head fixed",()=>{
 const tag=objectTags(target).find(t=>t.axis==="HEIGHT"&&t.opposite);
 assert.ok(tag);
 for(const amount of [.2,-.2]){
  const result=objectPreview({target,tag},tag.direction.clone().multiplyScalar(amount));
  assert.equal(result.valid,true);
  const next=result.target.wall.openings[0];
  assert.ok(Math.abs(next.heightM+next.sillHeightM-1.8)<1e-9);
  assert.ok(Math.abs(next.heightM-1-amount)<1e-9);
  assert.equal(result.target.wall.openings[1],wall.openings[1]);
 }
 for(const amount of [1,-1]){
  const result=objectPreview({target,tag},tag.direction.clone().multiplyScalar(amount));
  assert.equal(result.valid,false);assert.equal(result.target,target);
 }
 assert.equal(opening.heightM,1);assert.equal(opening.sillHeightM,.8);
 const door={...opening,openingKind:"door",sillHeightM:0,heightM:2.04};
 const doorTarget={...target,wall:{...wall,openings:[door]}};
 assert.ok(!objectTags(doorTarget).some(t=>t.axis==="HEIGHT"&&t.opposite));
 assert.equal(objectPreview({target:doorTarget,tag},tag.direction.clone().multiplyScalar(.1)).valid,false);
});
