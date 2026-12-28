import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {buildMenuLayout,EMPTY_ITEM_BROWSER} from "../src/catalogueMenu.ts";
import {EMPTY_BUILD} from "../src/buildPlacement.ts";
import {createBuildOverlay} from "../src/buildScene.ts";
import {menuButtonAt,displayedMenuAction} from "../src/toolWheelInput.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const wall={proposalId:"w",scopeKey:"s",levelId:"ground",start:[0,0],end:[4,0],heightM:2.4,openings:[]};
const q={selectedWall:null,gridM:.05,axis:"auto",nudgeM:.05,pinned:false,help:false,deleteArmed:false,simpleHome:true};
const build={...EMPTY_BUILD,walls:[wall]};
const menu=(workspace,extra={},state=build)=>buildMenuLayout(state,"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,{available:true,enabled:false,changed:false},{mode:"inspect",canUndo:true,canRedo:false,levels:["ground"],level:"ground"},{...q,workspace,...extra});
test("the same toolboxes as the desktop plus six footer actions; all new pages have bounded nonoverlapping hit regions",()=>{
 const home=menu("home");assert.deepEqual(home.buttons.slice(0,12).map(b=>b.label),["Walls","Doors & windows","Rooms","Slabs","Roof","Items","Framing","View","Site","Check","Finishes","Nudge"]);assert.equal(home.buttons.length,18);
 for(const page of ["home","walls","openings","rooms","slabs","roof","items","framing","site","nudge","build","edit","finishes","furnish","view","review","settings","precision","comfort"]){
  const l=menu(page);for(const [i,b] of l.buttons.entries()){
   assert.ok(b.x>=0&&b.y>=0&&b.x+b.w<=l.width&&b.y+b.h<=l.height);
   assert.equal(menuButtonAt(l,b.x+b.w/2,b.y+b.h/2),b.disabled?-1:i,b.label);
   for(const n of l.buttons.slice(i+1))assert.ok(b.x+b.w<=n.x||n.x+n.w<=b.x||b.y+b.h<=n.y||n.y+n.h<=b.y);
  }
 }
 assert.ok(!menu("build",{},EMPTY_BUILD).buttons.some(b=>b.label==="Door"));assert.ok(!menu("build").buttons.some(b=>b.label==="Copy storey above"));
 assert.ok(menu("settings").buttons.some(b=>b.action.page==="advanced"));
 assert.equal(displayedMenuAction(home,menu("build"),0),null);
});
test("contextual wall retains edit controls but hides unavailable openings; advanced remains accessible",()=>{
 const l=menu("home",{selectedWall:wall});assert.ok(l.buttons.some(b=>b.label==="Move wall"));assert.ok(!l.buttons.some(b=>b.label==="Doors & windows"));assert.ok(l.buttons.some(b=>b.label==="Advanced"));
});
test("recent materials and furniture are filtered by category",()=>{
 const material=ITEM_CATALOGUE.find(i=>i.visual.kind==="surface"),fixture=ITEM_CATALOGUE.find(i=>i.visual.kind==="fixture");
 const recentItems=[material.id,fixture.id,"removed-id"];
 assert.deepEqual(menu("finishes",{recentItems}).buttons.filter(b=>b.action.area==="workspace-recent").map(b=>b.action.itemId),[material.id]);
 assert.deepEqual(menu("furnish",{recentItems}).buttons.filter(b=>b.action.area==="workspace-recent").map(b=>b.action.itemId),[fixture.id]);
});
test("settings expose current values and allow exiting an active teleport",()=>{
 const precision=menu("precision",{objectGrid:0});
 assert.ok(precision.buttons.some(b=>b.label==="Snap: off"));
 const view=menu("view",{allDimensions:true});
 assert.ok(view.buttons.some(b=>b.label==="Hide all dimensions"));
 const comfort=menu("comfort",{teleport:true,canTeleport:false});
 assert.ok(comfort.buttons.some(b=>b.label==="Exit teleport"&&!b.disabled));
 assert.ok(!menu("comfort",{teleport:false,canTeleport:false}).buttons.some(b=>b.action.action==="teleport"));
});
test("floor finish tool is available only with a usable floor",()=>{
 assert.ok(!menu("finishes",{canDrawFloorPolygon:false}).buttons.some(b=>b.action.area==="floor-polygon"));
 assert.ok(menu("finishes",{canDrawFloorPolygon:true}).buttons.some(b=>b.action.area==="floor-polygon"));
});
test("rectangular hover updates single outline without full GPU texture upload",()=>{
 const old=globalThis.document;globalThis.document={createElement(){return {width:0,height:0,getContext(){return {setTransform(){},clearRect(){},fillRect(){},strokeRect(){},beginPath(){},arc(){},closePath(){},fill(){},stroke(){},fillText(){}};}};}};
 let overlay;try{
 const scene=new THREE.Scene();overlay=createBuildOverlay(scene);const l=menu("home");
 const panel=scene.children.find(o=>o.renderOrder===23),texture=panel.material.map;
 overlay.drawMenu(l,-1);const version=texture.version;overlay.drawMenu(l,0);assert.equal(texture.version,version);assert.equal(panel.children[0].visible,true);
 overlay.drawMenu(l,1);assert.equal(texture.version,version);overlay.drawMenu(l,-1);assert.equal(panel.children[0].visible,false);
 overlay.drawMenu(menu("build"),0);assert.ok(texture.version>version);
 }finally{overlay?.dispose();if(old===undefined)delete globalThis.document;else globalThis.document=old;}
});
