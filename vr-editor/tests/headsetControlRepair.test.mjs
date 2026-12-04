import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {aimBuild,draftGesturePreview} from "../src/buildScene.ts";
import {draftHandlePoints,pickDraftEditHandle} from "../src/draftEditHandles.ts";
import {beginSlabBodyDrag,objectDelta,objectPreview} from "../src/objectEditHandles.ts";
import {ceilingSurfaceArea} from "../src/ceilingFeatures.ts";
const w={proposalId:"wall",scopeKey:"scope",levelId:"ground",start:[0,0],end:[4,0],heightM:2.4,openings:[]};
const state={...EMPTY_BUILD,walls:[w]};
const V=(...a)=>new THREE.Vector3(...a);
const ray=(origin,point)=>new THREE.Ray(origin.clone(),point.clone().sub(origin).normalize());
const overhead=(x,z)=>new THREE.Ray(V(x,8,z),V(0,-1,0));
const act=(s,a)=>updateBuild(s,a,"scope","ground",STARTING_SIZES);
test("point-by-point ceiling makes a true nonrectangular mesh and undo restores geometry",()=>{
 let s=act(EMPTY_BUILD,{kind:"tool",tool:"ceiling-polygon"});
 for(const [i,p] of [[0,0],[4,0],[4,1],[2,1],[2,3],[0,3]].entries()){
  const aim=aimBuild(s,"ground",STARTING_SIZES,overhead(...p));assert.ok(aim.hit);
  s=act(s,{kind:"place",hit:aim.hit,id:"p"+i});
 }
 assert.equal(s.ceilings.length,0);assert.equal(s.ceilingPoints.points.length,6);
 const close=aimBuild(s,"ground",STARTING_SIZES,overhead(.1,.1));assert.ok(close.hit);assert.match(close.hint,/close ceiling/);
 s=act(s,{kind:"place",hit:close.hit,id:"L"});
 assert.equal(s.ceilings.length,1);assert.equal(s.ceilings[0].polygon.length,6);
 assert.ok(Math.abs(ceilingSurfaceArea(s.ceilings[0])-8)<1e-6);
 assert.equal(act(s,{kind:"undo"}).ceilings.length,0);
});
test("fixed-hand headset aiming really changes wall height and length",()=>{
 const shape={kind:"wall",object:w},origin=V(2,1.5,3),height=draftHandlePoints(shape,true).find(h=>h.axis==="height"&&!h.heightDirection);
 const start=ray(origin,V(...height.position)),g=pickDraftEditHandle(shape,start,true);
 assert.equal(g.handleAxis,"height");
 const next=draftGesturePreview(g,STARTING_SIZES,ray(origin,V(2,2.8,0)),state,[2,3],{},false,1,1.5);
 assert.ok(next.action);assert.ok(next.action.wall.heightM>2.6);
 const end=draftHandlePoints(shape,true).find(h=>h.mode==="stretch"&&h.stretchStart===false);
 const grip=pickDraftEditHandle(shape,ray(origin,V(...end.position)),true);
 assert.equal(grip.mode,"stretch");
 const stretch=draftGesturePreview(grip,STARTING_SIZES,ray(origin,V(4.5,end.position[1],0)),state,[2,3],{magnetic:false});
 assert.ok(stretch.action);assert.ok(stretch.action.wall.end[0]>4.2);
});
test("overhead height and thickness handles have separate positions and change their actual dimensions",()=>{
 const shape={kind:"wall",object:w},grips=draftHandlePoints(shape,true,true);
 for(const axis of ["height","thickness"]){
  const h=grips.find(h=>h.axis===axis),[x,,z]=h.position;
  const g=pickDraftEditHandle(shape,overhead(x,z),true,true);assert.equal(g.handleAxis,axis);
  const direction=h.planDirection;
  const next=draftGesturePreview(g,STARTING_SIZES,overhead(x+direction[0]*.2,z+direction[1]*.2),state);
  assert.ok(next.action);
  if(axis==="height")assert.equal(next.action.wall.heightM,2.6);
  else assert.equal(next.action.wall.assembly.thicknessMm,316);
  assert.notEqual(act(state,next.action),state);
 }
});
test("slab can be moved by aiming while holding trigger anywhere on its body",()=>{
 const slab={id:"s",levelId:"ground",kind:"garage",x:0,z:0,widthM:3,depthM:3,topM:.01,thicknessMm:100};
 const origin=V(1,2,4),hand=origin.clone(),target={kind:"slab",slab};
 const g=beginSlabBodyDrag(target,ray(origin,V(.3,.01,.4)),hand);assert.ok(g);
 const delta=objectDelta(g,ray(origin,V(1.3,.01,.4)),hand,1,0);
 const next=objectPreview(g,delta);assert.ok(next.valid);assert.ok(next.target.slab.x>.5);assert.equal(next.target.slab.widthM,3);
});
