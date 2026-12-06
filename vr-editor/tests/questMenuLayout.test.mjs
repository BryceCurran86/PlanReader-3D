import test from "node:test";
import assert from "node:assert/strict";
import {BUILD_TOOLS,EMPTY_BUILD} from "../src/buildPlacement.ts";
import {buildMenuLayout,EMPTY_ITEM_BROWSER} from "../src/catalogueMenu.ts";
import {menuButtonAt} from "../src/toolWheelInput.ts";
const wall={proposalId:"w",scopeKey:"s",levelId:"ground",start:[0,0],end:[4,0],heightM:2.4,openings:[]};
const state={...EMPTY_BUILD,walls:[wall]};
const q={selectedWall:null,gridM:.05,axis:"auto",nudgeM:.05,pinned:false,help:false,deleteArmed:false,magnetic:true,magnetDistance:.22};
const root=(build=EMPTY_BUILD,quest=q,canUndo=false,level="ground")=>buildMenuLayout(build,level,EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,{available:false,enabled:false,changed:false},{mode:"inspect",canUndo,canRedo:false,levels:["ground"],level},quest);
function assertTargets(layout){
 for(const [i,b] of layout.buttons.entries()){
  assert.ok(b.x>=0&&b.y>=0&&b.x+b.w<=layout.width&&b.y+b.h<=layout.height,b.label);
  assert.equal(menuButtonAt(layout,b.x+b.w/2,b.y+b.h/2),b.disabled?-1:i,b.label);
  for(const other of layout.buttons.slice(i+1))assert.ok(b.x+b.w<=other.x||other.x+other.w<=b.x||b.y+b.h<=other.y||other.y+other.h<=b.y,b.label+" overlaps "+other.label);
 }
}
test("recovered #4668 grouped full tools retain all original actions and safe hit regions",()=>{
 const layout=root();
 assert.deepEqual(layout.sections.map(s=>s.label),["BUILD & EDIT","MATERIALS, VIEWS & CONTROLS"]);
 for(const tool of BUILD_TOOLS)assert.ok(layout.buttons.some(b=>b.action.area==="build"&&b.action.action.kind==="tool"&&b.action.action.tool===tool.id),tool.id);
 assert.ok(layout.buttons.find(b=>b.label==="Door").disabled);
 assert.ok(layout.buttons.find(b=>b.label==="Undo").disabled);
 assert.equal(root(state,q,true).buttons.find(b=>b.label==="Door").disabled,false);
 assert.equal(root(state,q,true).buttons.find(b=>b.label==="Undo").disabled,false);
 assert.ok(root(state,q,true,"upper").buttons.find(b=>b.label==="Door").disabled);
 assertTargets(layout);
});
test("magnetic distance is accessible in full and compact advanced toolboxes",()=>{
 for(const quest of [q,{...q,compact:true}]){
  const layout=root(state,quest,true);
  const b=layout.buttons.find(b=>b.action.area==="quest"&&b.action.action==="magnet-distance");
  assert.ok(b);assert.equal(b.label,"Attraction 220mm");assert.equal(!!b.disabled,false);
  assertTargets(layout);
 }
});

test("selected wall workbench retains bounded controls and advanced object snap",()=>{
 const selected=root(state,{...q,simpleHome:true,selectedWall:wall},true);
 assert.ok(selected.buttons.length<=12);
 assert.ok(!selected.buttons.some(b=>b.action.action==="magnet-distance"));assert.ok(selected.buttons.some(b=>b.label==="Advanced"));assert.ok(selected.buttons.some(b=>b.action.area==="draft"&&b.action.action==="delete"));
 for(const menu of [root(state,q,true),root(state,{...q,compact:true},true)]){
  assert.ok(menu.buttons.some(b=>b.action.action==="object-grid"));
  assert.ok(menu.buttons.some(b=>b.action.action==="magnetic"));
 }
});

test("advanced selected wall retains historical rake and shared manipulation settings",()=>{
 const layout=root(state,{...q,simpleHome:false,compact:true,selectedWall:wall},true);
 assert.ok(layout.buttons.some(b=>b.action.area==="draft-grip"&&b.action.mode==="rake"));
 for(const action of ["drag-gain","magnetic","magnet-distance","object-grid"]){
   assert.ok(layout.buttons.some(b=>b.action.area==="quest"&&b.action.action===action&&!b.disabled),action);
 }
 assertTargets(layout);
});
