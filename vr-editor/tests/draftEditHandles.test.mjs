import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import * as THREE from "three";
import {draftHandlePoints,pickDraftEditHandle,createDraftEditHandles} from "../src/draftEditHandles.ts";
import {draftGesturePreview,directDraftGesture} from "../src/buildScene.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild,draftShape} from "../src/buildPlacement.ts";
const w={proposalId:"w",scopeKey:"scope",levelId:"ground",start:[0,0],end:[4,0],heightM:2.4,openings:[]};
const c={proposalId:"c",scopeKey:"scope",levelId:"ground",start:[0,0],end:[4,3],heightM:2.4};
const ray=(x,z)=>new THREE.Ray(new THREE.Vector3(x,8,z),new THREE.Vector3(0,-1,0));
test("wall centre moves, endpoints stretch around opposite anchor",()=>{
 const shape={kind:"wall",object:w};
 assert.equal(draftHandlePoints(shape).length,3);
 assert.equal(pickDraftEditHandle(shape,ray(2,0)).mode,"move");
 const start=pickDraftEditHandle(shape,ray(0,0));
 assert.equal(start.mode,"stretch");assert.equal(start.stretchStart,true);assert.deepEqual(start.anchor,[4,0]);
 const end=pickDraftEditHandle(shape,ray(4,0));
 assert.equal(end.stretchStart,false);assert.deepEqual(end.anchor,[0,0]);
 assert.equal(pickDraftEditHandle(shape,ray(1,1)),null);
});
test("ceiling corners stretch from opposite corners and centre moves",()=>{
 const shape={kind:"ceiling",object:c};
 assert.equal(draftHandlePoints(shape).length,5);
 assert.deepEqual(pickDraftEditHandle(shape,ray(4,3)).anchor,[0,0]);
 assert.equal(pickDraftEditHandle(shape,ray(2,1.5)).mode,"move");
 const view=createDraftEditHandles();view.update(shape);
 assert.equal(view.group.children.filter(x=>x.visible).length,5);
 view.update({kind:"wall",object:w});assert.equal(view.group.children.filter(x=>x.visible).length,3);
 view.update(null);assert.equal(view.group.visible,false);
});
test("handles do not select behind the controller or overlap on very short walls",()=>{
 const shape={kind:"wall",object:w};
 assert.equal(pickDraftEditHandle(shape,new THREE.Ray(new THREE.Vector3(0,8,0),new THREE.Vector3(0,1,0))),null);
 assert.equal(draftHandlePoints({kind:"wall",object:{...w,end:[.2,0]}}).length,1);
});

test("advanced top-down grips select translation rather than the overlapping height grip",()=>{
 for(const shape of [{kind:"wall",object:w},{kind:"ceiling",object:c}]){
  const [x,z]=shape.kind==="wall"?[2,0]:[2,1.5];
  const gesture=pickDraftEditHandle(shape,ray(x,z),true);
  assert.ok(gesture);assert.equal(gesture.mode,"move");assert.equal(gesture.handleAxis,undefined);
  assert.equal(gesture.handleY,shape.kind==="wall"?w.heightM/2:c.heightM+.16);
 }
});


test("rotation handle reports an invalid connected corner before committing the drag",()=>{
 const wideDoor={openingId:"wide",openingKind:"door",offsetM:.1,widthM:2.8,heightM:2.1,sillHeightM:0};
 const walls=[
  w,
  {...w,proposalId:"right",start:[4,0],end:[4,3],openings:[wideDoor]},
  {...w,proposalId:"back",start:[4,3],end:[0,3]},
  {...w,proposalId:"left",start:[0,3],end:[0,0]},
 ];
 const state={...EMPTY_BUILD,walls};
 const gesture={kind:"wall",mode:"move",levelId:"ground",previous:w,from:[3,0],anchor:[2,0],handleAxis:"rotate",handleY:2.56};
 const rotate=degrees=>{
  const radians=degrees*Math.PI/180;
  return ray(2+Math.cos(radians),Math.sin(radians));
 };
 const blocked=draftGesturePreview(gesture,STARTING_SIZES,rotate(15),state,undefined,{},true);
 assert.equal(blocked.action,null);
 assert.equal(blocked.aim.valid,false);
 assert.match(blocked.aim.hint,/Connected edit blocked/);
 const independent=draftGesturePreview(gesture,STARTING_SIZES,rotate(15),state);
 assert.equal(independent.aim.valid,true);
 assert.ok(independent.action);
 const allowed=draftGesturePreview(gesture,STARTING_SIZES,rotate(-15),state,undefined,{},true);
 assert.equal(allowed.aim.valid,true);
 const edited=updateBuild(state,allowed.action,"scope","ground",STARTING_SIZES);
 assert.notEqual(edited,state);
 assert.deepEqual(edited.walls[0].end,edited.walls[1].start);
 assert.deepEqual(edited.walls[0].start,edited.walls[3].end);
});


test("rotation ignores the undefined pivot direction and supports fine nonmagnetic movement",()=>{
 const state={...EMPTY_BUILD,walls:[w]};
 const g={kind:"wall",mode:"move",levelId:"ground",previous:w,from:[3,0],anchor:[2,0],handleAxis:"rotate",handleY:2.56};
 const aim=d=>ray(2+Math.cos(d*Math.PI/180),Math.sin(d*Math.PI/180));
 assert.equal(draftGesturePreview(g,STARTING_SIZES,ray(2,0),state),null);
 assert.equal(draftGesturePreview(g,STARTING_SIZES,aim(1),state),null);
 const fine=draftGesturePreview(g,STARTING_SIZES,aim(1),state,undefined,{magnetic:false});
 assert.ok(fine?.action);assert.match(fine.aim.hint,/Rotation · 1°/);
 const snapped=draftGesturePreview(g,STARTING_SIZES,aim(4),state,undefined,{magnetic:true});
 assert.ok(snapped?.action);assert.match(snapped.aim.hint,/Rotation · 5°/);
});

test("advanced ceiling edge grips hold the opposite edge and ignore perpendicular drag",()=>{
 const shape={kind:"ceiling",object:c};
 const grips=draftHandlePoints(shape,true);
 assert.equal(grips.length,10);
 const state={...EMPTY_BUILD,ceilings:[c]};
 for(const axis of ["width","depth"]){
  const pair=grips.filter(g=>g.axis===axis);
  assert.equal(pair.length,2);
  for(const grip of pair){
   const [x,,z]=grip.position;
   const g=pickDraftEditHandle(shape,ray(x,z),true,true);
   assert.equal(g?.handleAxis,axis);
   const positive=axis==="width"?x>2:z>1.5;
   const step=positive?.4:-.4;
   const preview=draftGesturePreview(g,STARTING_SIZES,ray(x+(axis==="width"?step:.2),z+(axis==="depth"?step:.2)),state);
   assert.equal(preview?.aim.valid,true);
   const changed=preview.action.ceiling;
   const bounds=[Math.min(changed.start[0],changed.end[0]),Math.max(changed.start[0],changed.end[0]),Math.min(changed.start[1],changed.end[1]),Math.max(changed.start[1],changed.end[1])];
   assert.deepEqual(bounds,axis==="width"?(positive?[0,4.4,0,3]:[-.4,4,0,3]):(positive?[0,4,0,3.4]:[0,4,-.4,3]));
   assert.equal(changed.heightM,c.heightM);
   assert.equal(changed.proposalId,c.proposalId);
  }
 }
 const view=createDraftEditHandles(true);view.update(shape,true);
 assert.equal(view.group.children.filter(x=>x.visible).length,9);
 view.dispose();
 assert.deepEqual(c.start,[0,0]);assert.deepEqual(c.end,[4,3]);
});

test("polygon ceiling follows direct move and edge stretch, with matching live outline and undo",()=>{
 const polygon=[[0,0],[4,0],[4,1],[2,1],[2,3],[0,3]];
 const ceiling={...c,polygon};
 const state={...EMPTY_BUILD,ceilings:[ceiling]};
 const shape={kind:"ceiling",object:ceiling};
 const move=pickDraftEditHandle(shape,ray(2,1.5),true,true);
 const moved=draftGesturePreview(move,STARTING_SIZES,ray(3,2),state);
 assert.ok(moved?.aim.valid);
 assert.deepEqual(moved.action.ceiling.polygon,polygon.map(([x,z])=>[x+1,z+.5]));
 assert.equal(moved.aim.line.length,7);
 assert.match(moved.aim.hint,/4000 × 3000 mm/);
 assert.ok(moved.aim.dimensionPosition.y>ceiling.heightM);
 const next=updateBuild(state,moved.action,"scope","ground",STARTING_SIZES);
 assert.notEqual(next,state);
 assert.deepEqual(updateBuild(next,{kind:"undo"},"scope","ground",STARTING_SIZES).ceilings,state.ceilings);
 const grip=pickDraftEditHandle(shape,ray(4,1.5),true,true);
 const stretched=draftGesturePreview(grip,STARTING_SIZES,ray(5,1.5),state);
 assert.ok(stretched?.aim.valid);
 assert.deepEqual(stretched.action.ceiling.polygon,polygon.map(([x,z])=>[x*1.25,z]));
 assert.match(stretched.aim.hint,/5000 × 3000 mm/);
 assert.deepEqual(ceiling.polygon,polygon);
 assert.equal(draftShape(ceiling,"stretch",[4,3],[0,3],[0,0]),null);
});
test("wall drag preserves off-grid length and reports actual live dimensions",()=>{
 const wall={...w,start:[.013,0],end:[4.013,0]};
 const moved=draftShape(wall,"move",[0,0],[.5,.5],[0,0]);
 assert.deepEqual(moved.start,[.513,.5]);assert.deepEqual(moved.end,[4.513,.5]);
 const state={...EMPTY_BUILD,walls:[w]};
 const move=pickDraftEditHandle({kind:"wall",object:w},ray(2,0),true,true);
 const preview=draftGesturePreview(move,STARTING_SIZES,ray(2,1),state);
 assert.ok(preview?.aim.valid);assert.match(preview.aim.hint,/4000 × 2400 mm/);
 assert.ok(preview.aim.dimensionPosition.y>2.4);
});

test("dimension overlay recognizes millimetres with real regex word boundaries",()=>{
 const source=readFileSync(new URL("../src/buildScene.ts",import.meta.url),"utf8");
 assert.ok(source.includes(String.raw`/\bmm\b/.test(aim.hint)`));
 assert.ok(!source.includes(String.raw`/\\bmm\\b/.test(aim.hint)`));
});

test("an L-shaped ceiling cannot steal selection inside its empty recess",()=>{
 const upper={...c,proposalId:"upper",heightM:3,polygon:[[0,0],[4,0],[4,1],[2,1],[2,3],[0,3]]};
 const lower={...c,proposalId:"lower"};
 const state={...EMPTY_BUILD,ceilings:[upper,lower]};
 const pick=(x,z)=>directDraftGesture(state,"ground",ray(x,z),"ceilings",true);
 assert.equal(pick(3,2)?.previous.proposalId,"lower");
 assert.equal(pick(1,2)?.previous.proposalId,"upper");
 assert.equal(directDraftGesture({...state,ceilings:[upper]},"ground",ray(3,2),"ceilings",true),null);
});
test("visible selected grips precede ordinary object-body selection in both input routes",()=>{
 const scene=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 const desktop=scene.slice(scene.indexOf("function pointerDown("),scene.indexOf("function trackPointer("));
 const vr=scene.slice(scene.indexOf("function beginXrGesture("),scene.indexOf("const selectStart0"));
 for(const route of [desktop,vr]){
  assert.ok(route.indexOf("selectedDraftGrip()")>=0);
  assert.ok(route.indexOf("selectedDraftGrip()")<route.indexOf("pickObject()"));
  assert.match(route,/explicitDraft[^\n]*\?\s*null\s*:\s*startObject\(/);
 }
});

test("XR grip hit radius matches visible diamond rather than nearby wall surface",()=>{
 const shape={kind:"wall",object:w};
 assert.ok(pickDraftEditHandle(shape,ray(2.22,0),true,true,"move"));
 assert.equal(pickDraftEditHandle(shape,ray(2.22,0),true,true,"move",.16),null);
 assert.ok(pickDraftEditHandle(shape,ray(2.08,0),true,true,"move",.16));
});
test("XR surface selection consumes press before a drag can be armed",()=>{
 const scene=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 const route=scene.slice(scene.indexOf("function beginXrGesture("),scene.indexOf("const selectStart0"));
 assert.match(route,/if\(gesture\.handleY===undefined\)\{[\s\S]*?menuConsumed\[index\]=true;[\s\S]*?return;/);
 assert.ok(route.indexOf("if(gesture.handleY===undefined)")<route.indexOf("xrGestures[index] = gesture"));
 assert.match(route,/if\(stacked&&"previous" in stacked\)\{menuConsumed\[index\]=true;interaction\.current\.onStackedEdit/);
});

test("selected wall stretch grip wins at a shared junction before body picking",()=>{
 const connected={...w,proposalId:"next",start:[4,0],end:[4,3]};
 const shape={kind:"wall",object:w};
 const g=pickDraftEditHandle(shape,ray(4,.18),true,true,"all",.24);
 assert.equal(g?.previous,w);assert.equal(g?.mode,"stretch");assert.equal(g?.stretchStart,false);
 const state={...EMPTY_BUILD,walls:[w,connected]};
 const preview=draftGesturePreview(g,STARTING_SIZES,ray(5,.18),state,undefined,{magnetic:true,magneticDistanceM:.22},true);
 assert.ok(preview?.action);
 const next=updateBuild(state,preview.action,"scope","ground",STARTING_SIZES);
 assert.notEqual(next,state);assert.deepEqual(next.walls[1].start,next.walls[0].end);
});
test("XR left trigger opens options and selected diamonds own the press before other geometry",()=>{
 const scene=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 const route=scene.slice(scene.indexOf("function beginXrGesture("),scene.indexOf("const selectStart0"));
 assert.match(route,/if\(handedness==="left"\)\{\s*toggleTools\(\);menuConsumed\[index\]=true;return;/);
 assert.ok(route.indexOf("const selectedGrip=selectedDraftGrip()")<route.indexOf("const stacked=stackedGesture()"));
 assert.ok(route.indexOf("xrGestures[index]=selectedGrip;return;")<route.indexOf("pickObject()"));
 assert.match(route,/gesture\.handleY===undefined&&alreadySelected[\s\S]*?selectEnd\(index\);toggleTools\(\);menuConsumed\[index\]=true;return;/);
});
