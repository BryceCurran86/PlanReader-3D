import test from "node:test";
import assert from "node:assert/strict";
import {junctionOffsets,subdivideLocalJunctions} from "../src/wallJunctionSubdivision.ts";
import {STARTING_SIZES,EMPTY_BUILD,planLength} from "../src/buildPlacement.ts";
import {emptyItemDraft,placeItem} from "../src/itemPlacement.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const wall=(proposalId,start,end,openings=[])=>({proposalId,start,end,openings,scopeKey:"local",levelId:"ground",heightM:2.4});
const run=(walls,items=emptyItemDraft("local"))=>{let i=0;return subdivideLocalJunctions({...EMPTY_BUILD,walls},items,"local","ground",STARTING_SIZES,()=> "section-"+ ++i);};
test("T junction splits once, preserves length, and does not split again",()=>{
 const walls=[wall("main",[0,0],[8,0]),wall("partition",[4,0],[4,3])];
 assert.deepEqual(junctionOffsets(walls[0],walls),[4]);
 const result=run(walls);assert.equal(result.count,1);assert.equal(result.build.walls.length,3);assert.equal(result.build.history.length,1);
 assert.equal(result.build.walls.reduce((n,w)=>n+planLength(w.start,w.end),0),11);
 assert.equal(run(result.build.walls,result.items).count,0);
});
test("cross junction subdivides both walls, multiple junctions preserve segment order",()=>{
 const result=run([wall("main",[0,0],[10,0]),wall("cross",[3,-2],[3,2]),wall("tee",[7,0],[7,2])]);
 assert.equal(result.count,3);assert.equal(result.build.walls.length,6);
 assert.deepEqual(result.build.walls.slice(0,3).map(w=>[w.start[0],w.end[0]]),[[0,3],[3,7],[7,10]]);
});
test("does not cut through a door or across a different floor",()=>{
 const door={openingId:"door",offsetM:3.5,widthM:1,heightM:2.04,sillHeightM:0,openingKind:"door"};
 const walls=[wall("main",[0,0],[8,0],[door]),wall("tee",[4,0],[4,3]),{...wall("other",[6,0],[6,3]),levelId:"upper"}];
 assert.deepEqual(junctionOffsets(walls[0],walls),[]);assert.equal(run(walls).count,0);
});
test("both original face finishes survive subdivision and one face can change independently",()=>{
 const paints=ITEM_CATALOGUE.filter(i=>i.group==="paint"&&i.targets.includes("wall"));assert.ok(paints.length>=3);
 const hit=(id,side,offset)=>({hostId:"draft-wall:"+id,target:"wall",point:[offset,1.2,0],normal:[0,0,-side],side,anchor:{kind:"wall",offsetM:offset}});
 let items=placeItem(emptyItemDraft("local"),"local","left",paints[0].id,hit("main",1,1),0);
 items=placeItem(items,"local","right",paints[1].id,hit("main",-1,1),0);
 const result=run([wall("main",[0,0],[8,0]),wall("tee",[4,0],[4,3])],items);
 assert.equal(result.items.items.length,4);
 const updated=placeItem(result.items,"local","changed",paints[2].id,hit("section-1",1,1),0);
 assert.equal(updated.items.length,4);
 assert.equal(updated.items.find(p=>p.hostId==="draft-wall:section-1"&&p.side===1).itemId,paints[2].id);
 assert.equal(updated.items.find(p=>p.hostId==="draft-wall:section-1"&&p.side===-1).itemId,paints[1].id);
 assert.equal(updated.items.find(p=>p.hostId==="draft-wall:main"&&p.side===1).itemId,paints[0].id);
});
