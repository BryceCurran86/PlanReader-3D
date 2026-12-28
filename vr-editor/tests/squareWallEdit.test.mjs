import test from "node:test";
import assert from "node:assert/strict";
import {moveWalls,stretchWall,wallSide,flushDelta,squareUpWalls,carryPolygons,furthest,wallRun} from "../src/squareWallEdit.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {localBuildingShell} from "../src/connectedDraftShell.ts";
import {localOutline} from "../src/localOutline.ts";
const ext={profile:"external-timber",thicknessMm:140,exteriorSide:"right",sourceRole:"exterior"},int={profile:"internal-timber",thicknessMm:116,exteriorSide:"left",sourceRole:"internal"};
const w=(id,start,end,assembly=ext,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"g",start,end,heightM:2.7,openings,assembly});
const o=(id,offsetM,widthM,openingKind="window")=>({openingId:id,openingKind,offsetM,widthM,heightM:1.2,sillHeightM:.9});
// the owner's pictures: a top side in two pieces, the big window wall on the right, a partition under the join
const house=()=>[w("left",[4,0],[0,0]),w("big",[12,0],[4,0],ext,[o("w1",.5,3),o("w2",4,3)]),w("west",[0,0],[0,8]),w("south",[0,8],[12,8]),w("east",[12,8],[12,0]),w("part",[4,0],[4,5],int)];
const ring=walls=>localOutline(walls.filter(x=>x.assembly.sourceRole==="exterior"));
const get=(e,id)=>e.walls.find(x=>x.proposalId===id);
const square=walls=>walls.every(x=>x.start[0]===x.end[0]||x.start[1]===x.end[1]);
test("moving the wall on the left out leaves the big window wall alone and every wall square",()=>{
 const before=house(),{edit}=moveWalls(before,["left"],[.1,-1.2]);
 assert.ok(edit);assert.equal(get(edit,"big"),before[1]);assert.ok(square(edit.walls));
 assert.deepEqual(get(edit,"left").start,[4,-1.2]);assert.deepEqual(get(edit,"west").start,[0,-1.2]);
 assert.ok(ring(edit.walls),"the outside still closes");assert.ok(Math.abs(ring(edit.walls).areaM2-100.8)<1e-9);
});
test("a return is added where nothing joins the step, faces outdoors, and closes up when the wall goes back",()=>{
 const before=house().filter(x=>x.proposalId!=="part"),out=moveWalls(before,["left"],[0,-1]).edit;
 assert.equal(out.added.length,1);const r=get(out,out.added[0]);assert.equal(wallRun(r).length,1);
 // outdoors is on the +x side of a step whose left part moved out
 const {u}=wallRun(r),left=[u[1],-u[0]];assert.equal(r.assembly.exteriorSide,left[0]>0?"left":"right");
 const back=moveWalls(out.walls,["left"],[0,1]).edit;assert.equal(back.walls.length,before.length);assert.deepEqual(back.removed,[r.proposalId]);
 const through=moveWalls(out.walls,["left"],[0,2]).edit;assert.ok(ring(through.walls));assert.ok(square(through.walls));
});
test("an added wall already standing at the join is used as the return",()=>{
 const before=[...house(),w("added",[4,0],[4,-2])],{edit}=moveWalls(before,["left"],[0,-2]);
 assert.equal(edit.added.length,0);assert.equal(get(edit,"added"),before[6]);assert.deepEqual(get(edit,"left").start,[4,-2]);
 const short=moveWalls(before,["left"],[0,-3]).edit;assert.equal(short.added.length,0);assert.deepEqual(get(short,"added").end,[4,-3]);
});
test("a whole side moves as one and its saved group does too",()=>{
 const before=house();assert.deepEqual(wallSide(before,"left").sort(),["big","left"]);
 const {edit}=moveWalls(before,wallSide(before,"left"),[0,-1]);assert.equal(edit.added.length,0);
 assert.equal(ring(edit.walls).areaM2,108);assert.deepEqual(get(edit,"part").start,[4,-1]);assert.deepEqual(get(edit,"big").openings,before[1].openings);
});
test("openings stay where they are in the building; one passed by a join goes to the next wall",()=>{
 const before=[w("a",[0,0],[6,0],ext,[o("one",1,1)]),w("b",[6,0],[12,0],ext,[o("two",.5,1)]),w("p",[6,0],[6,4],int)];
 const {edit}=moveWalls(before,["p"],[2,0]);assert.deepEqual(edit.openings,[{from:"b",to:"a",openingId:"two"}]);
 assert.equal(get(edit,"a").openings.find(x=>x.openingId==="two").offsetM,6.5);
 assert.match(moveWalls(before,["p"],[1,0]).reason,/window/);
 const part=furthest(k=>moveWalls(before,["p"],[1*k,0]),1);assert.ok(Math.abs(get(part.result.edit,"p").start[0]-6.5)<.011);assert.match(part.stopped,/window/);
});
test("pulling a wall out at a corner takes the end wall with it",()=>{
 const before=house(),{edit}=stretchWall(before,"south","end",1.5);assert.ok(square(edit.walls));
 assert.equal(ring(edit.walls).areaM2,108);assert.deepEqual(get(edit,"big").start,[13.5,0]);assert.equal(get(edit,"big").openings[0].offsetM,2);
 const free=stretchWall([w("x",[0,0],[3,0])],"x","start",.5).edit;assert.deepEqual(free.walls[0].start,[-.5,0]);
});
test("an angled neighbour keeps its angle",()=>{
 const before=[w("a",[0,0],[4,0]),w("b",[4,0],[6,2])],{edit}=moveWalls(before,["a"],[0,1]);
 assert.deepEqual(get(edit,"a").end,[5,1]);assert.deepEqual(get(edit,"b").start,[5,1]);
});
test("walls stop flush with each other and never cross",()=>{
 const before=house();assert.deepEqual(flushDelta([...before,w("far",[14,-1],[16,-1])],["left"],[0,-.95]),[0,-1]);
 assert.equal(moveWalls([...before,w("block",[2,-3],[2,-.5])],["left"],[0,-1]).edit,null);
});
test("rooms, floors and the outside shell follow with square steps",()=>{
 const room={proposalId:"c",scopeKey:"s",levelId:"g",heightM:2.7,start:[0,0],end:[12,8],polygon:[[.07,.07],[11.93,.07],[11.93,7.93],[.07,7.93]]};
 let s={...EMPTY_BUILD,walls:house().filter(x=>x.proposalId!=="part"),ceilings:[room]};
 s=updateBuild(s,{kind:"square-edit",square:{kind:"move",ids:["left"],delta:[0,-1]}},"s","g",STARTING_SIZES);
 assert.deepEqual(s.ceilings[0].polygon,[[.07,-.93],[3.93,-.93],[3.93,.07],[11.93,.07],[11.93,7.93],[.07,7.93]]);
 const shell=localBuildingShell(s.walls,[],{roof:"gable",pitchDeg:20,slabMm:100,slabEnabled:true});
 assert.ok(shell);assert.equal(Math.round(shell.floorM2),100);assert.ok(shell.roofM2>100);
 s=updateBuild(s,{kind:"square-edit",square:{kind:"move",ids:["left"],delta:[0,1]}},"s","g",STARTING_SIZES);
 assert.deepEqual(s.ceilings[0].polygon,room.polygon);
});
test("square up straightens nearly straight walls and closes small gaps",()=>{
 const before=[w("a",[0,0],[7.5,.15]),w("b",[7.5,.15],[20,0],ext,[o("x",1,3)]),w("c",[20,.05],[20,8]),w("d",[20,8],[0,8]),w("e",[.04,8],[0,0]),w("i",[4,.12],[4,8],int)];
 const r=squareUpWalls(before,"g","s");assert.ok(r);assert.ok(square(r.walls));assert.ok(ring(r.walls));assert.ok(r.furthestM<.16);
 assert.equal(squareUpWalls(r.walls,"g","s"),null);
});
test("grouping walls is one undo step and splits keep the group",()=>{
 let s={...EMPTY_BUILD,walls:house()};const act=a=>{s=updateBuild(s,a,"s","g",STARTING_SIZES);};
 act({kind:"group-walls",proposalIds:["left","big"],groupId:"g1"});assert.equal(s.walls[0].groupId,"g1");
 act({kind:"split-local-wall",proposalId:"left",newId:"n",offsetM:2});assert.equal(s.walls.find(x=>x.proposalId==="n").groupId,"g1");
 act({kind:"undo"});act({kind:"undo"});assert.equal(s.walls[0].groupId,undefined);
});
