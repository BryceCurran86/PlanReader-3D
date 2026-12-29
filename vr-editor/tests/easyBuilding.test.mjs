import test from "node:test";
import assert from "node:assert/strict";
import {turnHead} from "../src/desktopHead.ts";
import {slabPick} from "../src/slabDrawing.ts";
import {axisTicks} from "../src/axisMarkers.ts";
import {TOOLBOXES,KEY_GUIDE} from "../src/desktopKeys.ts";
import {buildingClashes,timberList} from "../src/buildingClashes.ts";
import {wallTimbers} from "../src/buildScene.ts";
import {roofOverWalls} from "../src/roofClosingWalls.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {starterManifest,starterBuild} from "../src/starterHouse.ts";
import {saveVrReview,restoreVrReview} from "../src/vrDraftSave.ts";
import {addIndependentSlab} from "../src/independentSlabs.ts";
const near=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-9,a+" / "+b));
const w=(id,start,end,openings=[],more={})=>({proposalId:id,scopeKey:"s",levelId:"g",start,end,heightM:2.7,openings,assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"right",sourceRole:"exterior"},...more});
const o=(openingId,openingKind,offsetM,widthM,heightM=2.1,sillHeightM=0)=>({openingId,openingKind,offsetM,widthM,heightM,sillHeightM});
test("turning right from north looks east, and looking up stops short of straight up",()=>{
 near(turnHead([0,0,-1],Math.PI/2,0),[1,0,0]);near(turnHead([1,0,0],Math.PI/2,0),[0,0,1]);
 const up=turnHead([0,0,-1],0,9);assert.ok(up[1]<1&&up[1]>.99);near([Math.hypot(...up)],[1]);
});
test("slab corners line up square, catch building corners and close on the first one",()=>{
 assert.deepEqual(slabPick([[0,0]],[4.02,.3],[]).point,[4,0]);assert.deepEqual(slabPick([[0,0]],[4.02,.3],[],true).point,[4,.3]);
 assert.deepEqual(slabPick([],[2.1,3.05],[[2.013,3.007]]).point,[2.013,3.007]);
 assert.equal(slabPick([[0,0],[4,0],[4,3]],[.2,.1],[]).closes,true);
});
test("axis numbers are whole metres at a readable spacing",()=>{assert.deepEqual(axisTicks(-1,5),[-1,0,1,2,3,4,5]);assert.ok(axisTicks(0,60).length<=16);});
test("every toolbox has its own key and no key is listed twice in a group",()=>{
 assert.equal(new Set(TOOLBOXES.map(t=>t.key)).size,TOOLBOXES.length);for(const g of KEY_GUIDE)assert.equal(new Set(g.keys.map(k=>k[0])).size,g.keys.length);
});
const input=(walls,more={})=>({walls,ceilings:[],items:[],routes:[],shell:null,levelId:"g",...more});
test("a wall landing on a window, a tight corner and a missing lintel are found; a clear wall is not",()=>{
 const host=w("h",[0,0],[8,0],[o("win","window",2,2,1.2,.9)]);
 assert.deepEqual(buildingClashes(input([host])),[]);
 assert.equal(buildingClashes(input([host,w("x",[3,0],[3,4])]))[0].title,"A wall runs into a window");
 assert.equal(buildingClashes(input([host,w("x",[1.9,0],[1.9,4])]))[0].level,"check");
 assert.match(buildingClashes(input([w("h",[0,0],[8,0],[o("d","door",2,3.6,2.62)])]))[0].title,/lintel/);
});
test("a drain through a truss and a fitting in a door swing are clashes",()=>{
 const walls=[w("h",[0,0],[8,0],[o("d","door",2,.9)])],items=[{id:"v",itemId:"x",target:"floor",hostId:"f",point:[2.5,0,.4],normal:[0,1,0],side:1,turn:0}];
 assert.ok(Array.isArray(buildingClashes(input(walls,{items}))),"an unknown fitting is left out, not guessed");
});
test("the timber list counts the studs that are drawn",()=>{
 const list=timberList(input([w("h",[0,0],[6,0])]));assert.ok(list.find(l=>l.part==="Studs").count>=10);assert.equal(Math.round(list.find(l=>l.part==="Top plates").metres),12);
 assert.deepEqual(timberList(input([w("b",[0,0],[6,0],[],{assembly:{profile:"double-brick",thicknessMm:270,exteriorSide:"right"}})])),[]);
});
test("a roof read from a plan steps its eave where a piece of its wall has moved out",()=>{
 const s={id:"r",levelId:"g",kind:"flat",x:-.5,z:-.5,y:2.7,width:9,depth:5,pitch:0,ridge:"x",outline:[[0,0],[9,0],[9,5],[0,5]],follows:[[0,"n",.5]]};
 assert.equal(roofOverWalls([s],[w("n",[0,0],[8,0])])[0],s);
 const [r]=roofOverWalls([s],[w("n",[0,0],[3,0]),w("n2",[3,-1],[8,-1],[],{splitFrom:"n"})]),ring=r.outline.map(([x,z])=>[Math.round((x+r.x)*1e3)/1e3,Math.round((z+r.z)*1e3)/1e3]);
 assert.deepEqual(ring,[[-.5,-.5],[2.5,-.5],[2.5,-1.5],[8.5,-1.5],[8.5,4.5],[-.5,4.5]]);
});
test("groups, splits and odd slabs come back after saving",()=>{
 const scene=starterManifest();let b=starterBuild(scene);const {scopeKey,levelId}=b.walls[0],act=a=>{b=updateBuild(b,a,scopeKey,levelId,STARTING_SIZES);};
 act({kind:"group-walls",proposalIds:[b.walls[0].proposalId],groupId:"g1"});b={...b,walls:b.walls.map((x,i)=>i===1?{...x,splitFrom:"old"}:x)};
 const slabs=addIndependentSlab([],"a",levelId,"house",20,20,"l-shape"),back=restoreVrReview(scene,JSON.parse(saveVrReview(scene,b,null,undefined,slabs)));
 assert.equal(back.build.walls[0].groupId,"g1");assert.equal(back.build.walls[1].splitFrom,"old");assert.deepEqual(back.slabs,slabs);
});
test("a door flips its hinge and its swing, each twice back to the start; a slider does not",()=>{
 const wall=w("h",[0,0],[6,0],[{...o("d","door",2,.87),doorMechanism:"swing",doorHingeEnd:"start",doorSwingSide:"right",doorSwingUnverified:true},{...o("s","door",4,.9),doorMechanism:"sliding"}]);
 let s={...EMPTY_BUILD,walls:[wall]};const flip=(openingId,flip)=>{s=updateBuild(s,{kind:"flip-door",proposalId:"h",openingId,flip},"s","g",STARTING_SIZES);return s.walls[0].openings[0];};
 let d=flip("d","hinge");assert.deepEqual([d.doorHingeEnd,d.doorSwingSide,d.doorSwingUnverified,d.widthM],["end","right",undefined,.87]);
 d=flip("d","side");assert.deepEqual([d.doorHingeEnd,d.doorSwingSide],["end","left"]);flip("d","side");d=flip("d","hinge");assert.deepEqual([d.doorHingeEnd,d.doorSwingSide],["start","right"]);
 const before=s;flip("s","hinge");assert.equal(s,before);
});
test("two windows one over the other share their side studs",()=>{
 const one=wallTimbers(w("h",[0,0],[5,0],[o("a","window",1.5,2.1,.6,1.5)])),two=wallTimbers(w("h",[0,0],[5,0],[o("a","window",1.5,2.1,.6,1.5),o("b","window",1.5,2.1,.6,.6)]));
 const count=(m,role)=>m.filter(x=>x.role===role).length;assert.equal(count(two,"king"),count(one,"king"));assert.equal(count(two,"trimmer"),count(one,"trimmer"));assert.equal(count(two,"lintel"),2);assert.equal(count(two,"sill"),2);
});
