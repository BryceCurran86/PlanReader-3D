import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {rakeCeilingEdge,ceilingSurfaceArea,ceilingProfileOffset} from "../src/ceilingFeatures.ts";
import {activeDraftHandles,pickDraftEditHandle,createDraftEditHandles} from "../src/draftEditHandles.ts";
import {draftGesturePreview} from "../src/buildScene.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {buildMenuLayout,EMPTY_ITEM_BROWSER} from "../src/catalogueMenu.ts";
const c={proposalId:"c",scopeKey:"s",levelId:"ground",start:[0,0],end:[4,3],heightM:2.4};
const state={...EMPTY_BUILD,ceilings:[c]};
const V=(...a)=>new THREE.Vector3(...a);
const above=(x,z)=>new THREE.Ray(V(x,8,z),V(0,-1,0));
const height=(c,x,z)=>c.heightM+ceilingProfileOffset(c,x,z);
test("either ceiling edge can rise, opposite height and footprint remain exact",()=>{
 for(const side of ["min","max"]){
  const next=rakeCeilingEdge(c,{axis:"x",side},.6);
  assert.ok(next);assert.deepEqual(next.start,c.start);assert.deepEqual(next.end,c.end);
  assert.equal(height(next,side==="min"?0:4,1),3);
  assert.equal(height(next,side==="min"?4:0,1),2.4);
  assert.ok(Math.abs(ceilingSurfaceArea(next)-3*Math.hypot(4,.6))<1e-7);
  const flat=rakeCeilingEdge(next,{axis:"x",side},-.6);
  assert.equal(flat.profile,undefined);assert.equal(flat.heightM,2.4);
 }
});
test("selected rake grip raises one side in overhead and undo restores the original",()=>{
 const shape={kind:"ceiling",object:c},edges=activeDraftHandles(shape,true,true,"rake");
 assert.equal(edges.length,4);
 const [x,,z]=edges.find(h=>h.ceilingEdge.axis==="x"&&h.ceilingEdge.side==="min").position;
 const g=pickDraftEditHandle(shape,above(x,z),true,true,"rake");
 assert.equal(g.handleAxis,"rake");
 const preview=draftGesturePreview(g,STARTING_SIZES,above(x-.4,z),state);
 assert.ok(preview.action);assert.equal(height(preview.action.ceiling,0,1),2.8);assert.equal(height(preview.action.ceiling,4,1),2.4);
 const next=updateBuild(state,preview.action,"s","ground",STARTING_SIZES);
 assert.notEqual(next,state);assert.equal(updateBuild(next,{kind:"undo"},"s","ground",STARTING_SIZES).ceilings,state.ceilings);
 assert.equal(activeDraftHandles({kind:"ceiling",object:next.ceilings[0]},true,true,"rake").length,2);
 assert.equal(rakeCeilingEdge(next.ceilings[0],{axis:"z",side:"min"},.3),null);
});
test("focused wall modes render only the requested grips and no floating labels",()=>{
 const wall={proposalId:"w",scopeKey:"s",levelId:"ground",start:[0,0],end:[4,0],heightM:2.4,openings:[]},shape={kind:"wall",object:wall},view=createDraftEditHandles(true);
 for(const [mode,n] of [["move",1],["stretch",2],["rotate",1],["thickness",1]]){
  view.update(shape,false,mode);assert.equal(view.group.children.filter(o=>o.visible).length,n);
 }
 assert.ok(view.group.children.every(m=>m.children.every(c=>!c.isSprite)));view.dispose();
 const q={selectedWall:wall,gridM:.05,axis:"auto",nudgeM:.05,pinned:false,help:false,deleteArmed:false,simpleHome:true};
 const layout=buildMenuLayout({...EMPTY_BUILD,walls:[wall]},"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,{available:false,enabled:false,changed:false},{mode:"inspect",canUndo:false,canRedo:false},q);
 assert.ok(layout.buttons.length<=12);for(const mode of ["move","stretch","rotate","height","thickness"])assert.ok(layout.buttons.some(b=>b.action.area==="draft-grip"&&b.action.mode===mode));
 const ceiling=buildMenuLayout(state,"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,{available:false,enabled:false,changed:false},{mode:"inspect",canUndo:false,canRedo:false},{...q,selectedWall:null,selectedCeiling:c});
 assert.ok(ceiling.buttons.some(b=>b.action.area==="draft-grip"&&b.action.mode==="rake"));
});
